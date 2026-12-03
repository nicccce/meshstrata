#!/usr/bin/env python3
"""One actual UI clipboard -> relocated roles/node standalone installation handoff."""
import argparse
import contextlib
import hashlib
import importlib.util
import json
import os
import pathlib
import pty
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
import complete as c

def write(p, v):
    c.lib.write(p, v)

def free(p):
    s = os.statvfs(p)
    return s.f_bavail * s.f_frsize

def selected_hashes(root):
    return {
        str(p.relative_to(root)): c.sha(p)
        for part in ('etc/meshstrata-controller', 'var/lib/meshstrata-controller')
        for p in (root / part).rglob('*')
        if p.is_file() and not p.is_symlink()
    }
# Resolve only our marked, cold source and newly owned output.
a = argparse.ArgumentParser()
a.add_argument('--run', type=pathlib.Path, required=True)
a.add_argument('--suffix', required=True)
a.add_argument('--resume-prepared', type=pathlib.Path)
a.add_argument('--resume-installed', type=pathlib.Path)
a.add_argument('--candidate-handoff', type=pathlib.Path)
a.add_argument('--automatic-observe', action='store_true')
args = a.parse_args()
if args.candidate_handoff:
    readiness = json.loads(args.candidate_handoff.read_text())
    if readiness['status'] != 'ready_for_QA':
        print(json.dumps(dict(status='waiting_for_ready_handoff', stage=readiness.get('stage'))))
        raise SystemExit(3)
index = args.run.resolve()
assert index.parent == ROOT / '.local/coremedia' and (not index.exists())
assert args.suffix.isalnum() and len(args.suffix) < 5
index.mkdir(mode=0o700, parents=True)
os.umask(0o077)
run, ram = c.owned(ROOT / '.local/coredeploy/run1')
out = ram / ('media-node-handoff' + args.suffix)
assert not out.exists()
out.mkdir(mode=0o700)
(index / 'private-output').write_text(str(out) + '\n')
names = {k: 'alpine-openrc-firstcmd' + k + args.suffix for k in ('c', 'n')}
roots = {k: ram / (name + '-root') for k, name in names.items()}
previous_arg = args.resume_installed or args.resume_prepared
if previous_arg:
    previous = previous_arg.resolve()
    assert previous.parent == ROOT / '.local/coremedia'
    old = json.loads((previous / 'result.json').read_text())
    assert old['proof'].get('cleanup_c') and old['proof'].get('cleanup_n')
    names = old['case_names']
    roots = {k: ram / (name + '-root') for k, name in names.items()}
    assert (roots['n'] / 'etc/meshstrata-node').exists() == bool(args.resume_installed)
    for root in roots.values():
        assert not pathlib.Path((root / '.cd-cgroup').read_text().strip()).exists()
source = ram / 'alpine-openrc-first3-root'
assert not pathlib.Path((source / '.cd-cgroup').read_text().strip()).exists()
source_before = selected_hashes(source)
session = json.loads((ram / 'alpine-openrc-first3-acceptance1/private-session.json').read_text())
media = pathlib.Path(json.loads((ROOT / '.local/offline-media-contract.json').read_text())['directory'])
pins = json.loads(pathlib.Path(__file__).with_name('approved-pins.json').read_text())
mount_name = '/media/ui-node-release'
node_dir = mount_name + '/releases/meshstrata-b16-local-rc1/roles/node'
key_file = mount_name + '/releases/meshstrata-b16-local-rc1/review-key.pub'
phase = 'prepare_isolated_resources'
result = 'fail'
failure = None
proof = {}
events = []
instances = {}
servers = []
browser = None
tokens = [session['password']]
start = time.monotonic()
candidate = None
controller_binary = media / 'releases/controller-egress-recovery-v1/meshstrata-controller'
qa_file = ROOT / '.local/offline-media-node-qa.json'
if args.candidate_handoff:
    qa_file = ROOT / '.local/offline-media-observe-fix-qa.json'
    assert args.automatic_observe and not previous_arg, 'new candidate needs a fresh scoped Node case'


def event(step, **v):
    events.append(dict(step=step, at=c.lib.stamp(), seconds=round(time.monotonic() - start, 6), **v))
    write(out / 'events.json', events)
    print(step, flush=True)

# Each native manager has its own PID, mount, and service state.
# Only the controlled private network is shared between these two instances.
def boot(key, peer=None):
    name = names[key]
    root = roots[key]
    cg = pathlib.Path('/sys/fs/cgroup') / ('meshstrata-cd-run1-' + name + '-' + str(time.monotonic_ns()))
    cg.mkdir()
    (root / '.cd-cgroup').write_text(str(cg) + '\n')

    def own():
        with (cg / 'cgroup.procs').open('w') as f:
            f.write(str(os.getpid()))
    flags = ['--mount', '--pid', '--fork', '--uts', '--ipc', '--cgroup', '--kill-child=KILL']
    argv = ['unshare', *flags, *([] if peer else ['--net']), str(ROOT / 'scripts/integration/coreopenrc/first_init.sh'), str(root), 'alpine']
    if peer:
        argv = ['nsenter', '--target', str(peer), '--net', *argv]
    with (out / (key + '-boot.log')).open('wb') as log:
        p = subprocess.Popen(argv, stdout=log, stderr=log, start_new_session=True, preexec_fn=own)
    end = time.monotonic() + 40
    while time.monotonic() < end:
        try:
            pid, _, _ = c.target(run, name)
            live = pathlib.Path('/proc') / str(pid) / 'root'
            level = (live / 'run/openrc/softlevel').read_text().strip()
            pending = live / 'run/openrc/starting'
            if level == 'default' and (not pending.exists() or not list(pending.iterdir())):
                return Instance(run, name, out)
        except (FileNotFoundError, RuntimeError):
            pass
        assert p.poll() is None, 'own native init exited'
        time.sleep(0.2)
    raise RuntimeError('native own default runlevel bounded wait')

# Transfer protected stdin, then execute clipboard bytes verbatim under a real PTY.
def install_exact(inst, request):
    command_file = pathlib.Path(request['command_file'])
    input_file = pathlib.Path(request['input_file'])
    assert command_file.parent == input_file.parent == out / 'browser'
    text = command_file.read_text()
    parts = shlex.split(text)
    assert parts[:2] == ['sh', './install.sh'] and '--approve-local-policy' not in parts and (parts[-2:] == ['<', '/secure/node-setup.input'])
    assert parts[parts.index('--trust-key') + 1] == key_file
    assert parts[parts.index('--trust-key-sha256') + 1] == pins['keys']['b16']
    assert parts[parts.index('--installer-sha256') + 1] == proof['installer_sha256']
    generated = json.loads(input_file.read_text())
    token = generated['enrollment_token']
    tokens.append(token)
    assert token not in text and generated['plan']['node_id'] == request['node_id']
    ca = pathlib.Path(request['ca_file'])
    assert ca.parent == out / 'browser'
    fingerprint = hashlib.sha256(ssl.PEM_cert_to_DER_cert(ca.read_text())).hexdigest()
    assert fingerprint == request['ca_fingerprint'] == parts[parts.index('--ca-fingerprint') + 1]
    secure = inst.root / 'secure'
    secure.chmod(0o700)
    shutil.copyfile(input_file, secure / 'node-setup.input')
    shutil.copyfile(ca, secure / 'node-control-ca.pem')
    (secure / 'node-setup.input').chmod(0o600)
    (secure / 'node-control-ca.pem').chmod(0o600)
    original_input_sha = c.sha(input_file)
    assert c.sha(secure / 'node-setup.input') == original_input_sha
    argv = c.module('handoff_env', ROOT / 'scripts/integration/coredeploy/environment.py').command(
        run,
        inst.name,
        '/bin/sh',
        '-c',
        text
    )
    cwd = '/proc/' + str(inst.pid) + '/root' + node_dir
    argv = ['--wd=' + cwd if v.startswith('--wd=') else v for v in argv]
    began = time.monotonic()
    child, fd = pty.fork()
    if child == 0:
        inst.join_owned_cgroup()
        os.execve(
            '/usr/bin/nsenter',
            argv,
            {'PATH': '/usr/sbin:/usr/bin:/sbin:/bin', 'LANG': 'C', 'TERM': 'dumb'}
        )
    transcript = bytearray()
    approved = False
    status = None
    try:
        while time.monotonic() - began < 180:
            if select.select([fd], [], [], 0.2)[0]:
                try:
                    b = os.read(fd, 65536)
                except OSError:
                    b = b''
                transcript.extend(b)
            if not approved and b'Type APPROVE to install this exact local policy:' in transcript:
                assert request['node_id'].encode() in transcript and b'meshstrata-node' in transcript
                os.write(fd, b'APPROVE\n')
                approved = True
            done, value = os.waitpid(child, os.WNOHANG)
            if done:
                status = value
                break
        if status is None:
            os.kill(child, signal.SIGTERM)
            os.waitpid(child, 0)
            raise RuntimeError('exact page command bounded wait')
        while select.select([fd], [], [], 0)[0]:
            try:
                b = os.read(fd, 65536)
            except OSError:
                break
            if not b:
                break
            transcript.extend(b)
    finally:
        os.close(fd)
        (out / 'installer-PTY.log').write_bytes(bytes(transcript).replace(token.encode(), b'[redacted]'))
    assert approved, 'normal terminal approval absent'
    code = os.waitstatus_to_exitcode(status)
    proof['installer_exit'] = code
    assert code == 0, 'exact page command failed'
    assert c.sha(input_file) == c.sha(secure / 'node-setup.input') == original_input_sha
    return dict(
        exit=code,
        seconds=time.monotonic() - began,
        command_sha256=hashlib.sha256(text.encode()).hexdigest(),
        unmodified_clipboard_command=True,
        unmodified_downloaded_input=True,
        input_sha256=original_input_sha,
        PTY_approved=True,
        cwd=node_dir
    )
try:
    if args.candidate_handoff:
        checker = c.module('observe_candidate', pathlib.Path(__file__).with_name('candidate-check.py'))
        candidate = checker.check(args.candidate_handoff)
        assert candidate['status'] == 'verified', 'candidate not ready_for_QA; no instances started'
        proof['candidate'] = {k: v for k, v in candidate.items() if k != 'assets'}
        pins['original']['controller'] = candidate['controller_sha256']
        controller_binary = pathlib.Path(candidate['binary'])
        media = pathlib.Path(candidate['media_directory'])
        pins['reviewed_media_entry_sha256'] = candidate['media_entry_sha256']
        assert free(ROOT) >= 220 << 20 and free(ram) >= 160 << 20
    assert c.sha(media / 'media.sh') == pins['reviewed_media_entry_sha256']
    expected_checksums = candidate['media_checksums_sha256'] if candidate else json.loads(
        (ROOT / 'scripts/integration/coremedia/evidence.json').read_text()
    )['independently_derived_transport']['checksums_sha256']
    assert c.sha(media / 'SHA256SUMS') == expected_checksums
    proof['medium_entry_sha256'] = c.sha(media / 'media.sh')
    proof['topology'] = dict(
        top_media_sh=(media / 'media.sh').is_file(),
        top_install_sh=(media / 'install.sh').exists(),
        node_install_sh=(media / 'releases/meshstrata-b16-local-rc1/roles/node/install.sh').is_file()
    )
    assert proof['topology'] == dict(top_media_sh=True, top_install_sh=False, node_install_sh=True)
    approved_installer = ROOT / '.local/b16rc-delivery/meshstrata-b16-local-rc1/roles/node/meshstrata-installer'
    proof['installer_sha256'] = c.sha(approved_installer)
    assert c.sha(media / 'releases/meshstrata-b16-local-rc1/roles/node/meshstrata-installer') == proof['installer_sha256']
    assert c.sha(media / 'releases/meshstrata-b16-local-rc1/review-key.pub') == pins['keys']['b16']
    # Prepare or reopen our lightweight instances; never reinstall on continuation.
    ctrlroot = roots['c']
    if not previous_arg:
        for key, name in names.items():
            subprocess.run(
                ['python3', '-B', str(ROOT / 'scripts/integration/coreopenrc/first_prepare.py'), str(run), name],
                check=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE
            )
        helper = c.module('handoff_copy', ROOT / 'scripts/integration/coreopenrc/prepare.py')
        ctrlroot = roots['c']
        for rel in ('etc/meshstrata-controller', 'var/lib/meshstrata-controller', 'etc/init.d/meshstrata-controller'):
            helper.copy(source / rel, ctrlroot / rel)
        for account in ('passwd', 'group', 'shadow', 'gshadow'):
            src = source / 'etc' / account
            dst = ctrlroot / 'etc' / account
            if src.exists():
                entries = [x for x in src.read_bytes().splitlines(keepends=True) if x.startswith(b'meshstrata-controller:')]
                if entries:
                    dst.write_bytes(dst.read_bytes() + b''.join(entries))
        link = ctrlroot / 'etc/runlevels/default/meshstrata-controller'
        link.symlink_to('/etc/init.d/meshstrata-controller')
        storage = pathlib.Path(json.loads((ctrlroot / '.first-opt.json').read_text())['storage'])
        old_storage = run / 'alpine-openrc-first3-opt/meshstrata-controller'
        helper.copy(old_storage, storage / 'meshstrata-controller')
        binary = storage / 'meshstrata-controller/meshstrata-controller'
        shutil.copyfile(controller_binary, binary)
        binary.chmod(0o755)
        assert c.sha(binary) == pins['original']['controller']
    if candidate:
        # Renew expired test web trust only in this new clone. Never change source state/time.
        from prefix import old as fixture_tools
        ca_pin = fixture_tools.tls(out / 'fresh-web-tls')
        config = json.loads((ctrlroot / 'etc/meshstrata-controller/controller.json').read_text())
        for filename, field in (
            ('ca.pem', 'web_ca_file'), ('web.pem', 'tls_cert_file'), ('web.key', 'tls_key_file')
        ):
            target = ctrlroot / config['secure'][field].lstrip('/')
            target.write_bytes((out / 'fresh-web-tls' / filename).read_bytes())
        proof['fresh_test_web_CA_on_owned_clone'] = True
        proof['test_web_CA_fingerprint'] = ca_pin
    instances['c'] = boot('c')
    instances['n'] = boot('n', instances['c'].pid)
    host_net = os.readlink('/proc/self/ns/net')
    fd = os.open('/proc/' + str(instances['c'].pid) + '/ns/net', os.O_RDONLY)
    os.setns(fd)
    os.close(fd)
    assert os.readlink('/proc/self/ns/net') != host_net
    assert os.readlink('/proc/' + str(instances['c'].pid) + '/ns/net') == os.readlink('/proc/' + str(instances['n'].pid) + '/ns/net')
    assert os.readlink('/proc/' + str(instances['c'].pid) + '/ns/pid') != os.readlink('/proc/' + str(instances['n'].pid) + '/ns/pid')
    proof['resumed_own_prepared_instances'] = bool(args.resume_prepared)
    proof['separate_node_PID_mount_state_and_service'] = True
    proof['shared_own_isolated_network_only'] = True
    echo = c.lib.TCP(('127.0.0.1', session['canary']), c.lib.Echo)
    threading.Thread(target=echo.serve_forever, daemon=True).start()
    servers.append(echo)
    fixture = c.q.Run(
        out,
        controller_binary,
        media / 'releases/meshstrata-b16-local-rc1/roles/node/meshstrata-agent',
        media / 'releases/meshstrata-b16-local-rc1/roles/node/mihomo'
    )
    if args.resume_installed:
        prior = pathlib.Path((previous / 'private-output').read_text().strip())
        original = json.loads((prior / 'browser/node-setup.input').read_text())
        choices = original['plan']['choices']
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.minimum_version = ssl.TLSVersion.TLSv1_3
        ctx.load_cert_chain(prior / 'tls-fixture/cert.pem', prior / 'tls-fixture/key.pem')
        fixture.reality = c.lib.TCP(
            ('127.0.0.1', int(choices['reality_destination'].rsplit(':', 1)[1])),
            c.lib.Reality
        )
        fixture.reality.context = ctx
        threading.Thread(target=fixture.reality.serve_forever, daemon=True).start()
        fixture.destination = choices['reality_destination']
    else:
        fixture.fixture()
    servers.append(fixture.reality)
    cfg = json.loads((ctrlroot / 'etc/meshstrata-controller/controller.json').read_text())
    http = c.lib.HTTP(session['origin'], ctrlroot / cfg['secure']['web_ca_file'].lstrip('/'))
    c.wait(lambda: http.raw('GET', '/readyz', status=(200,), authenticated=False)[2] == 200, 30)
    proof['controller'] = instances['c'].service_snapshot('controller', pins['original']['controller'])
    raw, _, _ = http.raw('GET', '/', status=(200,), authenticated=False)
    proof['served_index_sha256'] = hashlib.sha256(raw).hexdigest()
    expected_index = candidate['index_sha256'] if candidate else json.loads(
        (ROOT / 'scripts/integration/coreopenrc/first-install-evidence.json').read_text()
    )['browser']['served_index_sha256']
    assert proof['served_index_sha256'] == expected_index
    node = instances['n']
    destination = node.root / mount_name.lstrip('/')
    destination.mkdir(mode=0o755, parents=True, exist_ok=True)
    node.ns_mount('mount', '--bind', media, destination)
    node.ns_mount('mount', '-o', 'remount,bind,ro', destination)
    mounts = node.cli('cat', '/proc/mounts').stdout.decode()
    proof['medium_mount_readonly'] = any((v.split()[1] == mount_name and 'ro' in v.split()[3].split(',') for v in mounts.splitlines()))
    assert proof['medium_mount_readonly']
    assert node.cli('sh', '-c', 'command -v openssl', check=False).returncode != 0
    proof['Node_no_OpenSSL'] = True
    event('frozen_Controller_real_UI_and_independent_empty_Alpine_Node_ready')
    # Browser owns create/plan/copy/download/apply. Python only transfers and installs.
    phase = 'actual_UI_copy_and_original_input'
    ui = out / 'browser'
    ui.mkdir(mode=0o700)
    pool = c.lib.port()
    while pool > 65531:
        pool = c.lib.port()
    metadata = dict(
        root=str(ROOT),
        output=str(ui),
        origin=session['origin'],
        password=session['password'],
        node_origin=session['node_origin'],
        pool=pool,
        canary_port=session['canary'],
        reality_destination=fixture.destination,
        key_sha256=pins['keys']['b16'],
        installer_sha256=proof['installer_sha256'],
        release_key_file=key_file,
        web_cert_file=str(ctrlroot / cfg['secure']['tls_cert_file'].lstrip('/'))
    )
    if args.automatic_observe:
        metadata['observe_mode'] = 'real'
    if candidate:
        metadata['candidate_assets'] = candidate['assets']
    if args.resume_installed:
        metadata.update(resume_node=original['plan']['node_id'])
    write(out / 'browser-input.json', metadata)
    env = dict(
        os.environ,
        LD_LIBRARY_PATH=str(ROOT / '.local/browser-check/libs/usr/lib/x86_64-linux-gnu'),
        FONTCONFIG_FILE=str(ROOT / '.local/browser-check/fonts.conf')
    )
    if candidate:
        # route.fetch uses Node TLS, so give only this browser process the owned test CA.
        env['NODE_EXTRA_CA_CERTS'] = str(ctrlroot / cfg['secure']['web_ca_file'].lstrip('/'))
    with (out / 'browser.log').open('wb') as log:
        browser = subprocess.Popen(
            ['node', str(pathlib.Path(__file__).with_name('node-handoff.mjs')), str(out / 'browser-input.json')],
            stdout=log,
            stderr=log,
            env=env,
            start_new_session=True,
            preexec_fn=instances['c'].join_owned_cgroup
        )
    if args.resume_installed:
        request = json.loads((prior / 'browser/install-request.json').read_text())
        agent_cfg = json.loads((node.root / 'etc/meshstrata-node/agent.json').read_text())
        assert agent_cfg['control']['node_id'] == original['plan']['node_id'] == request['node_id']
        proof['installation'] = old['proof']['installation']
        proof['original_installation_index'] = str(previous.relative_to(ROOT))
        proof['continuation_without_reinstallation_or_reapply'] = True
        proof['Node_service_after_PTY'] = node.service_snapshot('agent', pins['original']['agent'])
        http.api(
            'POST',
            '/api/v1/auth/login',
            dict(username='admin', password=session['password']),
            status=(204,)
        )
        http.csrf = http.api('GET', '/api/v1/auth/session')['csrf_token']
    else:
        end = time.monotonic() + 100
        while not (ui / 'install-request.json').exists():
            assert browser.poll() is None, 'actual UI failed before handoff'
            assert time.monotonic() < end, 'UI handoff bounded wait'
            time.sleep(0.2)
        request = json.loads((ui / 'install-request.json').read_text())
        phase = 'exact_copied_command_from_media_roles_node'
        assert free(ROOT) >= 180 << 20 and free(ram) >= 148 << 20
        proof['installation'] = install_exact(node, request)
        event('exact_clipboard_command_exit0_after_normal_PTY_approval')
        agent_cfg = json.loads((node.root / 'etc/meshstrata-node/agent.json').read_text())
        original = json.loads(pathlib.Path(request['input_file']).read_text())
        assert agent_cfg['control']['node_id'] == original['plan']['node_id'] == request['node_id']
        outbox = json.loads((node.root / 'var/lib/meshstrata-node/setup/outbox.json').read_text())
        assert outbox['receipt']['state'] == 'accepted'
        assert outbox['plan']['plan'] == original['plan']['plan']
        http.api(
            'POST',
            '/api/v1/auth/login',
            dict(username='admin', password=session['password']),
            status=(204,)
        )
        http.csrf = http.api('GET', '/api/v1/auth/session')['csrf_token']
        reported = http.api('GET', '/api/v1/nodes/' + request['node_id'] + '/setup')
        assert reported['state'] == 'reported' and reported['report'] == outbox['report']['report']
        proof['report_matches_original_plan_and_original_Node_ID'] = True
        proof['Node_service_after_PTY'] = node.service_snapshot('agent', pins['original']['agent'])
        write(ui / 'install-result.json', dict(result='pass'))
    phase = 'real_UI_apply_original_Node_current_ready'
    assert browser.wait(timeout=100) == 0, 'actual UI report/apply/observe failed'
    proof['browser'] = json.loads((ui / 'result.json').read_text())
    assert proof['browser']['result'] == 'pass'
    ready = http.api('GET', '/api/v1/nodes/' + request['node_id'] + '/setup')
    assert ready['node_id'] == original['plan']['node_id'] and ready['state'] == 'ready' and ready['prepared']['preparation']['observation']['current']
    if args.automatic_observe:
        proof['real_automatic_observation'] = json.loads((ui / 'automatic-observation.json').read_text())
        assert proof['real_automatic_observation']['mode'] == 'real'
        if not proof['real_automatic_observation']['backendBusyObserved']:
            # Separate, explicitly synthetic response check against the SAME served bundle.
            phase = 'separate_controlled_BUSY_on_same_candidate_HTTPS_page'
            controlled_ui = out / 'controlled-busy-browser'
            controlled_ui.mkdir(mode=0o700)
            controlled_metadata = dict(
                metadata,
                output=str(controlled_ui),
                observe_mode='controlled-busy',
                resume_node=request['node_id'],
                expected_plan=original['plan']['plan'],
                expected_revision=ready['node_revision'],
            )
            write(out / 'controlled-browser-input.json', controlled_metadata)
            with (out / 'controlled-browser.log').open('wb') as log:
                browser = subprocess.Popen(
                    ['node', str(pathlib.Path(__file__).with_name('node-handoff.mjs')),
                     str(out / 'controlled-browser-input.json')],
                    stdout=log, stderr=log, env=env, start_new_session=True,
                    preexec_fn=instances['c'].join_owned_cgroup,
                )
            assert browser.wait(timeout=100) == 0, 'controlled BUSY page check failed'
            proof['controlled_BUSY_observation'] = json.loads(
                (controlled_ui / 'automatic-observation.json').read_text()
            )
            proof['controlled_browser'] = json.loads((controlled_ui / 'result.json').read_text())
    proof['original_requested_Node_current_ready'] = True
    proof['node_health'] = json.loads(node.cli(
        '/opt/meshstrata-node/meshstrata-agent',
        'healthcheck',
        '-config',
        '/etc/meshstrata-node/agent.json'
    ).stdout)
    proof['Controller_still_healthy'] = http.raw(
        'GET',
        '/readyz',
        status=(200,),
        authenticated=False
    )[2] == 200
    proof['medium_entry_unchanged'] = c.sha(media / 'media.sh') == pins['reviewed_media_entry_sha256']
    result = 'pass'
    phase = 'complete'
    event('real_report_explicit_apply_same_original_Node_current_ready')
except BaseException as e:
    failure = dict(first_step=phase, type=type(e).__name__)
    (out / 'private-traceback.txt').write_text(traceback.format_exc())
    if (out / 'browser').exists():
        write(out / 'browser/install-result.json', dict(result='fail', failure=failure))
    write(
        qa_file,
        dict(status='first_breakpoint', failure=failure, private_output=str(out))
    )
# Stop only this run's browser, fixtures, native services, and private init processes.
finally:
    if browser and browser.poll() is None:
        browser.terminate()
        with contextlib.suppress(subprocess.TimeoutExpired):
            browser.wait(10)
    for key in ('n', 'c'):
        if key in instances:
            with contextlib.suppress(Exception):
                instances[key].service('agent' if key == 'n' else 'controller', 'stop')
    for server in servers:
        with contextlib.suppress(Exception):
            server.shutdown()
            server.server_close()
    for key in ('n', 'c'):
        with contextlib.suppress(Exception):
            v = subprocess.run(
                ['python3', '-B', str(ROOT / 'scripts/integration/coredeploy/manage.py'), 'stop', str(run), names[key]],
                capture_output=True,
                timeout=75
            )
            proof['cleanup_' + key] = v.returncode == 0
    proof['original_cold_Controller_unchanged'] = selected_hashes(source) == source_before
    data = dict(
        result=result,
        phase=phase,
        failure=failure,
        proof=proof,
        events=events,
        seconds=time.monotonic() - start,
        case_names=names
    )
    write(out / 'result.json', data)
    write(index / 'result.json', data)
    write(
        qa_file,
        dict(status=result, failure=failure, private_output=str(out), proof=proof)
    )
    print(json.dumps(dict(result=result, failure=failure)), flush=True)
raise SystemExit(0 if result == 'pass' else 1)
