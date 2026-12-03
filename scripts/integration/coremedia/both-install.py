#!/usr/bin/env python3
"""Fresh native Linux BOTH installation through the signed medium top-level svc."""
import argparse
import contextlib
import hashlib
import json
import os
import pathlib
import pty
import secrets
import select
import shlex
import shutil
import signal
import ssl
import subprocess
import sys
import threading
import time
import traceback

sys.dont_write_bytecode = True
ROOT = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'scripts/integration/coreopenrc'))
from first_support import Instance
from prefix import old as fixture_tools
import complete as c


def free(path):
    value = os.statvfs(path)
    return value.f_bavail * value.f_frsize


def mount_opt(root):
    """Called only inside the owned private mount namespace before native init."""
    metadata = json.loads((root / '.media-opt.json').read_text())
    run, ram = c.owned(pathlib.Path(metadata['run']))
    assert metadata['case'].startswith(('ubuntu-media-first', 'alpine-media-first'))
    assert root == ram / (metadata['case'] + '-root')
    storage = pathlib.Path(metadata['storage'])
    assert storage == run / (metadata['case'] + '-opt')
    assert json.loads((storage / '.media-opt-owner.json').read_text()) == metadata
    subprocess.run(['mount', '--bind', str(storage), str(root / 'opt')], check=True)


class Ubuntu(Instance):
    # The historical support class dispatched by case name; this new case dispatches by platform.
    def service(self, role, action):
        unit = 'meshstrata-' + ('node' if role == 'agent' else 'controller')
        return self.cli('systemctl', action, unit, timeout=45)

    def service_snapshot(self, role, expected):
        unit = 'meshstrata-' + ('node' if role == 'agent' else 'controller')
        processes = c.wait(lambda: self.processes(role, expected), 30)
        assert len(processes) == 1
        fields = self.cli(
            'systemctl', 'show', unit,
            '--property=ActiveState,SubState,User,Group,MainPID,FragmentPath,StandardOutput,StandardError',
        ).stdout.decode()
        service = dict(line.split('=', 1) for line in fields.splitlines() if '=' in line)
        assert service['ActiveState'] == 'active' and service['SubState'] == 'running'
        account = next(
            row.split(':') for row in (self.root / 'etc/passwd').read_text().splitlines()
            if row.split(':')[0] == service['User']
        )
        assert int(account[2]) == processes[0]['uid'] != 0
        template = 'etc/systemd/system/' + unit + '.service'
        return dict(
            process=processes[0], account=account[0], service=service,
            template_sha256=c.sha(self.root / template),
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', type=pathlib.Path, required=True)
    parser.add_argument('--suffix', required=True)
    parser.add_argument('--handoff', type=pathlib.Path,
                        default=ROOT / '.local/offline-media-observe-fix-handoff.json')
    parser.add_argument('--platform', choices=('ubuntu', 'alpine'), default='ubuntu')
    args = parser.parse_args()
    platform = args.platform
    manager = 'systemd' if platform == 'ubuntu' else 'openrc'
    assert args.suffix.isalnum() and len(args.suffix) < 5
    index = args.run.resolve()
    assert index.parent == ROOT / '.local/coremedia' and not index.exists()
    assert json.loads(args.handoff.read_text())['status'] == 'ready_for_QA'
    run, ram = c.owned(ROOT / '.local/coredeploy/run1')
    name = platform + '-media-first' + args.suffix
    root, storage = ram / (name + '-root'), run / (name + '-opt')
    out = ram / ('media-both-' + ('' if platform == 'ubuntu' else platform + '-') + args.suffix)
    assert not any(path.exists() for path in (root, storage, out))
    os.umask(0o077)
    index.mkdir(mode=0o700)
    out.mkdir(mode=0o700)
    (index / 'private-output').write_text(str(out) + '\n')
    phase, result, failure = 'candidate_and_capacity', 'fail', None
    proof, events, servers = {}, [], []
    instance = browser = active = None
    samples = []
    stop = threading.Event()
    budget_abort = threading.Event()
    sampler = None
    started = time.monotonic()
    password = secrets.token_urlsafe(24)
    private_values = [password]
    before_install = None

    def write(path, value):
        c.lib.write(path, value)

    def event(step, **details):
        events.append(dict(step=step, seconds=time.monotonic() - started, **details))
        write(out / 'events.json', events)
        print(json.dumps(dict(step=step, **details)), flush=True)

    def monitor():
        while not stop.wait(0.25):
            row = dict(root_free=free(ROOT), tmp_free=free(ram), seconds=time.monotonic() - started)
            samples.append(row)
            if row['root_free'] < 64 << 20 or row['tmp_free'] < 128 << 20:
                budget_abort.set()
                if active is not None:
                    with contextlib.suppress(ProcessLookupError):
                        os.killpg(active, signal.SIGTERM)

    def svc_args(*values):
        return [
            '/bin/sh', '-c', 'cd /media/approved-release && exec "$@"', '--',
            'sh', './media.sh', 'svc', *map(str, values),
        ]

    def invoke(label, values, stdin=None, expected=0):
        nonlocal active
        assert not budget_abort.is_set()
        began = time.monotonic()
        argv = svc_args(*values)
        write(out / (label + '-argv.json'), argv)
        process = instance.popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        active = process.pid
        try:
            stdout, stderr = process.communicate(stdin, timeout=180)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGTERM)
            stdout, stderr = process.communicate(timeout=15)
            raise
        finally:
            active = None
        for suffix, raw in [('stdout', stdout), ('stderr', stderr)]:
            for value in private_values:
                raw = raw.replace(value.encode(), b'[redacted]')
            (out / (label + '.' + suffix)).write_bytes(raw)
        event(label, exit=process.returncode, seconds_in_step=time.monotonic() - began)
        assert process.returncode == expected and not budget_abort.is_set(), 'formal svc exit mismatch'
        return json.loads(stdout.decode().strip().splitlines()[-1]) if stdout else None

    def continue_with_terminal(values, node_id):
        nonlocal active
        from environment import command
        argv = command(run, name, *svc_args(*values))
        write(out / 'continue-argv.json', svc_args(*values))
        began = time.monotonic()
        child, descriptor = pty.fork()
        if child == 0:
            instance.join_owned_cgroup()
            os.execve('/usr/bin/nsenter', argv, {'PATH': '/usr/sbin:/usr/bin:/sbin:/bin', 'TERM': 'dumb'})
        active = child
        transcript, approved, status = bytearray(), False, None
        try:
            while time.monotonic() - began < 180:
                if select.select([descriptor], [], [], 0.2)[0]:
                    try:
                        transcript.extend(os.read(descriptor, 65536))
                    except OSError:
                        pass
                if not approved and b'Type APPROVE to install this exact local policy:' in transcript:
                    assert node_id.encode() in transcript and b'meshstrata-node' in transcript
                    os.write(descriptor, b'APPROVE\n')
                    approved = True
                done, value = os.waitpid(child, os.WNOHANG)
                if done:
                    status = value
                    break
            if status is None:
                os.killpg(child, signal.SIGTERM)
                os.waitpid(child, 0)
                raise RuntimeError('formal BOTH continuation terminal bounded wait')
            while select.select([descriptor], [], [], 0)[0]:
                try:
                    chunk = os.read(descriptor, 65536)
                except OSError:
                    break
                if not chunk:
                    break
                transcript.extend(chunk)
        finally:
            active = None
            os.close(descriptor)
            raw = bytes(transcript)
            for value in private_values:
                raw = raw.replace(value.encode(), b'[redacted]')
            (out / 'continue-PTY.log').write_bytes(raw)
        code = os.waitstatus_to_exitcode(status)
        event('formal_both_continuation', exit=code, seconds_in_step=time.monotonic() - began)
        assert code == 0 and approved and not budget_abort.is_set()
        receipt = json.loads(bytes(transcript).decode().strip().splitlines()[-1])
        assert receipt['state'] == 'both_installed' and receipt['node_installed']
        return dict(exit=code, terminal_approved=True, seconds=time.monotonic() - began,
                    state=receipt['state'], node_installed=True)

    try:
        checker = c.module('both_candidate', pathlib.Path(__file__).with_name('candidate-check.py'))
        candidate = checker.check(args.handoff)
        assert candidate['status'] == 'verified'
        proof['candidate'] = {key: value for key, value in candidate.items() if key != 'assets'}
        media = pathlib.Path(candidate['media_directory'])
        node_role = media / 'releases/meshstrata-b16-local-rc1/roles/node'
        program_bytes = pathlib.Path(candidate['binary']).stat().st_size + sum(
            (node_role / binary).stat().st_size
            for binary in ('meshstrata-controller', 'meshstrata-agent', 'mihomo')
        )
        source = ROOT / '.local/b16service/run1' / (platform + '-root')
        assert (source / '.meshstrata-b16service').read_text() == platform + '\n'
        assert not pathlib.Path((source / '.b16s-cgroup').read_text().strip()).exists()
        banned = (
            'etc/meshstrata-controller', 'etc/meshstrata-node',
            'etc/systemd/system/meshstrata-controller.service',
            'etc/systemd/system/meshstrata-node.service',
            'etc/systemd/system/multi-user.target.wants/meshstrata-controller.service',
            'etc/systemd/system/multi-user.target.wants/meshstrata-node.service',
            'var/lib/meshstrata-controller', 'var/lib/meshstrata-node',
            'etc/init.d/meshstrata-controller', 'etc/init.d/meshstrata-node',
            'etc/runlevels/default/meshstrata-controller', 'etc/runlevels/default/meshstrata-node',
            'var/lib/apt', 'var/cache', 'var/log',
        )

        def ignore(folder, names):
            relative = pathlib.Path(folder).relative_to(source)
            return [entry for entry in names if any(
                str(relative / entry) == item or str(relative / entry).startswith(item + '/')
                for item in banned
            )]

        mutable_bytes = 0
        for part in ('etc', 'var'):
            for folder, dirs, files in os.walk(source / part, followlinks=False):
                ignored = ignore(folder, dirs + files)
                dirs[:] = [entry for entry in dirs if entry not in ignored]
                for entry in files:
                    file = pathlib.Path(folder) / entry
                    if entry not in ignored and not file.is_symlink():
                        mutable_bytes += file.stat().st_size
        proof['budget'] = dict(
            root_free_before=free(ROOT), tmp_free_before=free(ram),
            planned_program_bytes=program_bytes, mutable_OS_file_bytes=mutable_bytes,
            root_reserve=64 << 20, tmp_reserve=128 << 20,
        )
        assert free(ROOT) >= pathlib.Path(candidate['binary']).stat().st_size + (64 << 20)
        assert free(ram) - mutable_bytes - (48 << 20) >= 128 << 20
        root.mkdir(mode=0o755)
        root.chmod(0o755)
        storage.mkdir(mode=0o755)
        storage.chmod(0o755)
        for part in ('usr', 'bin', 'sbin', 'lib', 'lib64'):
            original = source / part
            if original.is_symlink():
                (root / part).symlink_to(original.readlink())
            elif original.is_dir():
                (root / part).mkdir(mode=0o755)
                (root / part).chmod(0o755)
        for part in ('etc', 'var'):
            shutil.copytree(source / part, root / part, symlinks=True, ignore=ignore)
        for account_file in ('passwd', 'group', 'shadow', 'gshadow'):
            path = root / 'etc' / account_file
            if path.exists():
                path.write_bytes(b''.join(line for line in path.read_bytes().splitlines(keepends=True)
                                         if not line.startswith((b'meshstrata-controller:', b'meshstrata-node:'))))
        for part in ('proc', 'sys', 'dev', 'run', 'tmp', 'root', 'opt', 'home', 'secure', 'media', 'srv',
                     'var/log', 'var/cache'):
            (root / part).mkdir(mode=0o755, parents=True, exist_ok=True)
            (root / part).chmod(0o755)
        (root / 'tmp').chmod(0o1777)
        metadata = dict(run=str(run), case=name, platform=platform)
        write(root / '.meshstrata-coredeploy', metadata)
        write(run / 'cases' / (name + '.json'), dict(root=str(root), platform=platform))
        opt_metadata = dict(run=str(run), case=name, storage=str(storage))
        write(root / '.media-opt.json', opt_metadata)
        write(storage / '.media-opt-owner.json', opt_metadata)
        absent = ['etc/meshstrata-controller', 'etc/meshstrata-node',
                  'var/lib/meshstrata-controller', 'var/lib/meshstrata-node']
        assert all(not (root / item).exists() for item in absent)
        assert not any((root / 'etc/systemd/system' / (unit + '.service')).exists()
                       for unit in ('meshstrata-controller', 'meshstrata-node'))
        assert not any((root / 'etc/init.d' / unit).exists() for unit in ('meshstrata-controller', 'meshstrata-node'))
        assert not any('meshstrata-' in line for line in (root / 'etc/passwd').read_text().splitlines())
        proof['clean'] = dict(product_config_state_and_units_absent=True,
                              product_accounts_absent=True, preinstalled_program_bytes=0)

        # Reuse the accepted native init setup, adding only the owned writable /opt bind.
        init_source = ROOT / 'scripts/integration/coredeploy/init.sh'
        text = init_source.read_text()
        hook = 'python3 -B ' + shlex.quote(str(pathlib.Path(__file__).resolve())) + ' --mount-opt "$root"\n'
        assert text.count('hostname "cd-$name"') == 1
        init = out / 'init.sh'
        init.write_text(text.replace('hostname "cd-$name"', hook + 'hostname "cd-$name"'))
        proof['base_init_sha256'] = c.sha(init_source)
        cg = pathlib.Path('/sys/fs/cgroup') / ('meshstrata-cd-run1-' + name + '-' + str(time.monotonic_ns()))
        cg.mkdir()
        (root / '.cd-cgroup').write_text(str(cg) + '\n')

        def join():
            (cg / 'cgroup.procs').write_text(str(os.getpid()))

        with (out / 'boot.log').open('wb') as log:
            boot = subprocess.Popen(
                ['unshare', '--mount', '--pid', '--fork', '--uts', '--ipc', '--net', '--cgroup',
                 '--kill-child=KILL', '/bin/bash', str(init), str(root), platform],
                stdout=log, stderr=log, start_new_session=True, preexec_fn=join,
            )
        phase = 'native_empty_' + manager + '_boot'
        deadline = time.monotonic() + 45
        while time.monotonic() < deadline:
            try:
                if platform == 'ubuntu':
                    instance = Ubuntu(run, name, out)
                    state = instance.cli('systemctl', 'show', 'q1b-test.target',
                                         '--property=ActiveState', '--value', timeout=3, check=False)
                    if state.returncode == 0 and state.stdout.strip() == b'active':
                        break
                else:
                    instance = Instance(run, name, out)
                    runtime = pathlib.Path('/proc') / str(instance.pid) / 'root/run/openrc'
                    if (runtime / 'softlevel').read_text().strip() == 'default':
                        starting = runtime / 'starting'
                        if not starting.exists() or not any(starting.iterdir()):
                            break
            except (FileNotFoundError, RuntimeError, subprocess.TimeoutExpired):
                pass
            assert boot.poll() is None
            time.sleep(0.2)
        else:
            raise RuntimeError('own native manager did not reach the isolated runlevel')
        manager_command = 'systemctl' if platform == 'ubuntu' else 'rc-service'
        proof['manager'] = instance.cli(manager_command, '--version').stdout.decode().splitlines()[0]
        proof['os_release'] = instance.cli('cat', '/etc/os-release').stdout.decode()
        descriptor = os.open('/proc/' + str(instance.pid) + '/ns/net', os.O_RDONLY)
        assert os.readlink('/proc/self/ns/net') != os.readlink('/proc/' + str(instance.pid) + '/ns/net')
        os.setns(descriptor)
        os.close(descriptor)
        mount = root / 'media/approved-release'
        mount.mkdir(mode=0o755)
        instance.ns_mount('mount', '--bind', media, mount)
        instance.ns_mount('mount', '-o', 'remount,bind,ro', mount)
        proof['medium_readonly'] = any(
            line.split()[1] == '/media/approved-release' and 'ro' in line.split()[3].split(',')
            for line in instance.cli('cat', '/proc/mounts').stdout.decode().splitlines()
        )
        assert proof['medium_readonly']
        sampler = threading.Thread(target=monitor, daemon=True)
        sampler.start()
        instance.secrets.append(password)
        event('new_clean_' + platform + '_native_' + manager + '_and_readonly_medium_ready')

        phase = 'formal_media_svc_install_both_first'
        tls = out / 'test-tls'
        pin = fixture_tools.tls(tls)
        (root / 'secure').chmod(0o700)
        for filename, destination in [('ca.pem', 'web-ca.pem'), ('web.pem', 'web-cert.pem'), ('web.key', 'web-key.pem')]:
            shutil.copyfile(tls / filename, root / 'secure' / destination)
            (root / 'secure' / destination).chmod(0o600)
        web, control = c.lib.port(), c.lib.port()
        origin, node_origin = 'https://127.0.0.1:' + str(web), 'https://127.0.0.1:' + str(control)
        echo = c.lib.TCP(('127.0.0.1', 0), c.lib.Echo)
        threading.Thread(target=echo.serve_forever, daemon=True).start()
        servers.append(echo)
        fixture = c.q.Run(out, pathlib.Path(candidate['binary']), node_role / 'meshstrata-agent', node_role / 'mihomo')
        fixture.fixture()
        servers.append(fixture.reality)
        http = c.lib.HTTP(origin, root / 'secure/web-ca.pem')
        first_values = [
            'install', '--role', 'both', '--public-origin', origin, '--listen', '127.0.0.1:' + str(web),
            '--control-origin', node_origin, '--control-listen', '127.0.0.1:' + str(control),
            '--canary', '127.0.0.1:' + str(echo.server_address[1]), '--tls-mode', 'import',
            '--tls-cert-file', '/secure/web-cert.pem', '--tls-key-file', '/secure/web-key.pem',
            '--web-ca-file', '/secure/web-ca.pem', '--web-ca-fingerprint', pin,
            '--admin-input-stdin', '--approve-local-policy',
        ]
        before_install = time.monotonic()
        initial = invoke('formal_both_first', first_values,
                         stdin=json.dumps(dict(username='admin', password=password)).encode(), expected=3)
        assert initial['state'] == 'node_setup_required' and initial['controller_installed']
        assert initial['controller_initialized'] and not initial['node_installed']
        proof['first_install'] = initial
        proof['controller'] = instance.service_snapshot('controller', candidate['controller_sha256'])
        assert proof['controller']['template_sha256'] == json.loads(args.handoff.read_text())['service']['templates'][
            'meshstrata-controller.service' if platform == 'ubuntu' else 'meshstrata-controller.openrc']
        assert http.raw('GET', '/readyz', status=(200,), authenticated=False)[2] == 200
        body, _, _ = http.raw('GET', '/', status=(200,), authenticated=False)
        assert hashlib.sha256(body).hexdigest() == candidate['index_sha256']
        proof['served_index_sha256'] = candidate['index_sha256']
        assert not (root / 'etc/meshstrata-node').exists()
        installed_manifest = root / 'etc/meshstrata-controller/install-state.json'
        proof['controller_install_state_sha256'] = c.sha(installed_manifest)
        proof['controller_landed_binary_sha256'] = c.sha(storage / 'meshstrata-controller/meshstrata-controller')
        event('formal_exit3_new_Controller_installed_native_service_HTTPS200')

        node_bytes = program_bytes - pathlib.Path(candidate['binary']).stat().st_size
        if free(ROOT) < node_bytes + (64 << 20) or free(ram) < 160 << 20:
            proof['node_capacity_gap'] = dict(
                root_missing=max(0, node_bytes + (64 << 20) - free(ROOT)),
                tmp_missing=max(0, (160 << 20) - free(ram)),
            )
            result, phase = 'partial_controller_only_environment', 'Node_continuation_space_gap'
            return 2

        phase = 'real_UI_new_identity_plan_and_input'
        ui = out / 'browser'
        ui.mkdir(mode=0o700)
        pool = c.lib.port()
        while pool > 65531:
            pool = c.lib.port()
        browser_input = dict(
            root=str(ROOT), output=str(ui), origin=origin, password=password, node_origin=node_origin,
            pool=pool, canary_port=echo.server_address[1], reality_destination=fixture.destination,
            key_sha256='9f76c35df648cd579e126ca5ec32bb39aeeb18c14d0c856258588b5c0e2e2678',
            installer_sha256='dfc7704d2a4f6fdcfbcb956e081f7b37539972601522adbc0c4ea448e34509ad',
            release_key_file='/media/approved-release/releases/meshstrata-b16-local-rc1/review-key.pub',
            web_cert_file=str(tls / 'web.pem'), candidate_assets=candidate['assets'],
            system=manager, node_name='Fresh ' + platform.title() + ' media BOTH Node', media_both=True,
            observe_mode='real',
        )
        write(out / 'browser-input.json', browser_input)
        environment = dict(
            os.environ, LD_LIBRARY_PATH=str(ROOT / '.local/browser-check/libs/usr/lib/x86_64-linux-gnu'),
            FONTCONFIG_FILE=str(ROOT / '.local/browser-check/fonts.conf'),
        )
        with (out / 'browser.log').open('wb') as log:
            browser = subprocess.Popen(
                ['node', str(pathlib.Path(__file__).with_name('node-handoff.mjs')), str(out / 'browser-input.json')],
                stdout=log, stderr=log, env=environment, start_new_session=True,
                preexec_fn=instance.join_owned_cgroup,
            )
        deadline = time.monotonic() + 100
        while not (ui / 'install-request.json').exists():
            assert browser.poll() is None and time.monotonic() < deadline
            time.sleep(0.2)
        request = json.loads((ui / 'install-request.json').read_text())
        original = pathlib.Path(request['input_file'])
        ca = pathlib.Path(request['ca_file'])
        assert original.parent == ca.parent == ui
        original_input = json.loads(original.read_text())
        assert original_input['plan']['node_id'] == request['node_id']
        private_values.append(original_input['enrollment_token'])
        assert hashlib.sha256(ssl.PEM_cert_to_DER_cert(ca.read_text())).hexdigest() == request['ca_fingerprint']
        (root / 'secure').chmod(0o700)
        for src, dest in [(original, 'node-setup.input'), (ca, 'node-control-ca.pem')]:
            shutil.copyfile(src, root / 'secure' / dest)
            (root / 'secure' / dest).chmod(0o600)
        input_sha = c.sha(original)
        assert c.sha(root / 'secure/node-setup.input') == input_sha

        phase = 'formal_media_svc_both_continuation'
        proof['continuation'] = continue_with_terminal([
            'install', '--role', 'both', '--node-input', '/secure/node-setup.input',
            '--node-ca-file', '/secure/node-control-ca.pem', '--node-ca-fingerprint', request['ca_fingerprint'],
            '--api-endpoint', origin.removeprefix('https://'),
            '--protect-endpoint', node_origin.removeprefix('https://'),
        ], request['node_id'])
        assert c.sha(original) == c.sha(root / 'secure/node-setup.input') == input_sha
        agent_cfg = json.loads((root / 'etc/meshstrata-node/agent.json').read_text())
        assert agent_cfg['control']['node_id'] == request['node_id']
        proof['input_unchanged'] = True
        proof['agent'] = instance.service_snapshot('agent', '18e89436d9576c73edd49615532cd08f3fc3073028d28e3ee8a2b88606981e87')
        http.api('POST', '/api/v1/auth/login', dict(username='admin', password=password), status=(204,))
        http.csrf = http.api('GET', '/api/v1/auth/session')['csrf_token']
        reported = http.api('GET', '/api/v1/nodes/' + request['node_id'] + '/setup')
        outbox = json.loads((root / 'var/lib/meshstrata-node/setup/outbox.json').read_text())
        assert reported['state'] == 'reported' and reported['report'] == outbox['report']['report']
        assert outbox['receipt']['state'] == 'accepted'
        assert outbox['plan']['plan'] == original_input['plan']['plan']
        proof['report_matches_original_input'] = True
        write(ui / 'install-result.json', dict(result='pass'))
        phase = 'real_UI_explicit_apply_original_Node_current_ready'
        assert browser.wait(timeout=100) == 0
        proof['browser'] = json.loads((ui / 'result.json').read_text())
        proof['observation'] = json.loads((ui / 'automatic-observation.json').read_text())
        ready = http.api('GET', '/api/v1/nodes/' + request['node_id'] + '/setup')
        assert ready['state'] == 'ready' and ready['node_id'] == request['node_id']
        assert ready['prepared']['preparation']['observation']['current']
        proof['current_ready'] = True
        proof['status'] = invoke('formal_final_status', ['status'])
        proof['controller_health'] = invoke('formal_controller_health', ['health', '--component', 'controller'])
        proof['node_health'] = invoke('formal_node_health', ['health', '--component', 'node'])
        proof['versions'] = {
            role: json.loads(instance.cli(binary, 'version').stdout)
            for role, binary in [('controller', '/opt/meshstrata-controller/meshstrata-controller'),
                                 ('agent', '/opt/meshstrata-node/meshstrata-agent')]
        }
        assert proof['status']['controller_active'] and proof['status']['node_active']
        proof['first_install_to_final_health_seconds'] = time.monotonic() - before_install
        result, phase = 'pass', 'complete'
        event('formal_top_level_media_BOTH_new_identity_and_real_UI_current_ready')
    except BaseException as error:
        failure = dict(first_step=phase, type=type(error).__name__)
        (out / 'private-traceback.txt').write_text(traceback.format_exc())
        if (out / 'browser').exists():
            write(out / 'browser/install-result.json', dict(result='fail'))
        event('first_breakpoint', **failure)
    finally:
        if browser and browser.poll() is None:
            browser.terminate()
            with contextlib.suppress(subprocess.TimeoutExpired):
                browser.wait(10)
        stop.set()
        if sampler:
            sampler.join(3)
        if instance:
            for role in ('agent', 'controller'):
                with contextlib.suppress(Exception):
                    instance.service(role, 'stop')
        for server in servers:
            with contextlib.suppress(Exception):
                server.shutdown()
                server.server_close()
        if (root / '.cd-cgroup').exists():
            cleanup = subprocess.run(
                ['python3', '-B', str(ROOT / 'scripts/integration/coredeploy/manage.py'), 'stop', str(run), name],
                capture_output=True, timeout=75,
            )
            proof['cleanup_exit'] = cleanup.returncode
            proof['own_cgroup_removed'] = not pathlib.Path((root / '.cd-cgroup').read_text().strip()).exists()
        proof['resources'] = dict(
            samples=len(samples), root_min=min((v['root_free'] for v in samples), default=free(ROOT)),
            tmp_min=min((v['tmp_free'] for v in samples), default=free(ram)), budget_abort=budget_abort.is_set(),
        )
        write(out / 'resource-samples.json', samples)
        record = dict(result=result, phase=phase, failure=failure, proof=proof, events=events,
                      seconds=time.monotonic() - started, case_name=name)
        write(out / 'result.json', record)
        write(index / 'result.json', record)
        summary = 'offline-media-both-qa.json' if platform == 'ubuntu' else 'offline-media-alpine-both-qa.json'
        write(ROOT / '.local' / summary,
              dict(status=result, failure=failure, private_index=str(index.relative_to(ROOT))))
        print(json.dumps(dict(result=result, failure=failure)), flush=True)
    return 0 if result == 'pass' else 1


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == '--mount-opt':
        mount_opt(pathlib.Path(sys.argv[2]).resolve())
    else:
        raise SystemExit(main())
