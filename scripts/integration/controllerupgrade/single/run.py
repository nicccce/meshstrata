#!/usr/bin/env python3
"""Standalone Controller first install and blocked, read-only upgrade preflight."""
import argparse
import base64
from contextlib import ExitStack
import importlib.util
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
import traceback

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
spec = importlib.util.spec_from_file_location('controllerupgrade_qa', HERE.parent/'qa.py')
qa = importlib.util.module_from_spec(spec)
spec.loader.exec_module(qa)
sys.path.insert(0, str(HERE.parent.parent/'b16platform'))
from support import tls  # noqa: E402

INTERFACE = 'https://127.0.0.1:18443'
CONTROL = 'https://127.0.0.1:18444'
UNIT = 'meshstrata-controller.service'
WORK = '/var/lib/meshstrata-controller-upgrade'
BLOCKED = {
    'CU_UPGRADE_TRANSACTION_MISSING', 'CU_SCHEMA_ROLLBACK_UNSUPPORTED',
    'CU_RESTORED_SERVICE_ADOPTION_UNSUPPORTED',
}
ENV = {'PATH': '/usr/sbin:/usr/bin:/sbin:/bin', 'LANG': 'C', 'HOME': '/root'}
FILE_PINS = {
    'main.py': '7106537c89469454df11dd7fb0a37c41851b6544826866d51f6064e6b433bb31',
    'profiles.json': '57b51f08044c5d16b612ad6194cf38e91efd70f0177a26c613d0ed9ece66b31a',
}


def command(*args, check=True, stdin=None, timeout=20):
    return subprocess.run(list(map(str, args)), input=stdin, check=check, env=ENV,
                          capture_output=True, timeout=timeout)


def mount(stack, *args, target):
    command('mount', *args, target)
    stack.callback(command, 'umount', target)


def bind(stack, source, target, readonly=True):
    mount(stack, '--bind', source, target=target)
    options = 'remount,bind,ro,nosuid,nodev' if readonly else 'remount,bind,exec,nosuid,nodev'
    command('mount', '-o', options, target)


def prepare(root, base):
    for relative in ('etc/systemd/system', 'var/lib', 'var/log', 'root', 'opt', 'tmp', 'run',
                     'usr', 'proc', 'sys', 'dev', 'media/source', 'media/target', 'secure',
                     'preflight', 'live-tools/lib', 'live-tools/python'):
        (root/relative).mkdir(parents=True, exist_ok=True, mode=0o755)
    for path in (root, *(item for item in root.rglob('*') if item.is_dir())):
        path.chmod(0o755)
    for name in ('bin', 'sbin', 'lib', 'lib64'):
        assert (base/name).readlink() == Path('usr')/name
        (root/name).symlink_to('usr/'+name)
    (root/'etc/os-release').symlink_to('../usr/lib/os-release')
    for name in ('login.defs', 'nsswitch.conf', 'ld.so.cache'):
        shutil.copyfile(base/'etc'/name, root/'etc'/name)
        (root/'etc'/name).chmod(0o644)
    for name, content in {
        'passwd': 'root:x:0:0:root:/root:/bin/bash\nnobody:x:65534:65534:nobody:/nonexistent:/sbin/nologin\n',
        'group': 'root:x:0:\nnogroup:x:65534:\n',
        'shadow': 'root:!:19000:0:99999:7:::\nnobody:!:19000:0:99999:7:::\n',
        'gshadow': 'root:!::\nnogroup:!::\n',
        'machine-id': secrets.token_hex(16)+'\n',
    }.items():
        path = root/'etc'/name
        path.write_text(content)
        path.chmod(0o600 if name in ('shadow', 'gshadow') else 0o644)
    (root/'etc/systemd/system/cu-single.target').write_text(
        '[Unit]\nDescription=Isolated Controller acceptance\nDefaultDependencies=no\nAllowIsolate=yes\n')
    (root/'etc/systemd/system/cu-single.target').chmod(0o644)
    (root/'.cu-single').touch()
    (root/'secure').chmod(0o700)
    for name in FILE_PINS:
        (root/'preflight'/name).touch()


def mount_inputs(root, base, stack):
    bind(stack, root, root, readonly=False)
    bind(stack, base/'usr', root/'usr')
    mount(stack, '-t', 'tmpfs', '-o', 'mode=1777,size=256m,nosuid,nodev', 'tmpfs', target=root/'tmp')
    bind(stack, qa.SOURCE, root/'media/source')
    bind(stack, qa.TARGET, root/'media/target')
    for name, wanted in FILE_PINS.items():
        source = qa.ENTRY.with_name(name)
        assert qa.sha(source) == wanted, 'preflight changed from independently reviewed build'
        destination = root/'preflight'/name
        bind(stack, source, destination)


def bind_python(root, stack):
    python = Path(sys.executable).resolve()
    standard = Path(sys.base_prefix)/'lib'/f'python{sys.version_info.major}.{sys.version_info.minor}'
    assert python.is_file() and (standard/'lib-dynload').is_dir()
    libraries = {}
    dependencies = (python, *[path for path in (standard/'lib-dynload').iterdir() if path.suffix == '.so'])
    for binary in dependencies:
        for row in command('ldd', binary).stdout.decode().splitlines():
            match = re.search(r'^\s*(?:(\S+) => )?(/\S+)\s+\(', row)
            if match:
                dep = Path(match[2])
                libraries[match[1] or dep.name] = dep.resolve(strict=True)
    loader = next(name for name in libraries if name.startswith('ld-linux-'))
    (root/'live-tools/bin').touch()
    bind(stack, python, root/'live-tools/bin')
    bind(stack, standard, root/'live-tools/python')
    for name, source in libraries.items():
        destination = root/'live-tools/lib'/name
        destination.touch()
        bind(stack, source, destination)
    return [f'/live-tools/lib/{loader}', '--library-path', '/live-tools/lib',
            '/live-tools/bin', '-B', '/preflight/main.py']


def wait(function, limit=35):
    deadline = time.monotonic() + limit
    while time.monotonic() < deadline:
        value = function()
        if value:
            return value
        time.sleep(.2)
    raise RuntimeError('owned instance did not reach expected state')


class Native:
    def __init__(self, root, out):
        self.root = root
        self.group = Path('/sys/fs/cgroup')/out.name
        self.group.mkdir()
        try:
            (self.group/'memory.max').write_text(str(768 << 20))
            (self.group/'pids.max').write_text('512')

            def join():
                (self.group/'cgroup.procs').write_text(str(os.getpid()))

            with (out/'boot.log').open('wb') as log:
                self.process = subprocess.Popen(
                    ['unshare', '--mount', '--propagation', 'private', '--pid', '--fork',
                     '--uts', '--ipc', '--net', '--cgroup', '--kill-child=KILL', '/bin/bash',
                     str(HERE/'boot.sh'), str(root), os.readlink('/proc/self/ns/net')],
                    stdin=subprocess.DEVNULL, stdout=log, stderr=log, env=ENV,
                    start_new_session=True, preexec_fn=join)
        except BaseException:
            self.group.rmdir()
            raise

    def pid(self):
        assert self.process.poll() is None, 'native systemd exited before checks'
        for row in (self.group/'cgroup.procs').read_text().split():
            proc = Path('/proc')/row
            try:
                if (proc.joinpath('comm').read_text().strip() == 'systemd' and
                        proc.joinpath('root').samefile(self.root)):
                    return row
            except FileNotFoundError:
                continue
        # systemd normally moves itself to init.scope.
        inner = self.group/'init.scope/cgroup.procs'
        if inner.is_file():
            for row in inner.read_text().split():
                try:
                    if (Path('/proc')/row/'root').samefile(self.root):
                        return row
                except FileNotFoundError:
                    continue
        return None

    def args(self, *args):
        pid = wait(self.pid)
        return ('nsenter', '--target', pid, '--mount', '--net', '--pid', '--uts', '--ipc',
                '--cgroup', '--root', '--wd', '/bin/sh', '-ec',
                'test -f /.cu-single; exec "$@"', '--', *args)

    def run(self, *args, **kwargs):
        return command(*self.args(*args), **kwargs)

    def shutdown(self):
        forced = False
        try:
            if self.process.poll() is None and self.pid():
                self.run('systemctl', '--no-block', 'exit', check=False, timeout=10)
            self.process.wait(timeout=20)
        except (subprocess.TimeoutExpired, AssertionError, OSError, RuntimeError):
            forced = True
            (self.group/'cgroup.kill').write_text('1')
            self.process.wait(timeout=10)
        if any(path.read_text().strip() for path in self.group.rglob('cgroup.procs')):
            forced = True
            (self.group/'cgroup.kill').write_text('1')
            wait(lambda: not any(path.read_text().strip() for path in self.group.rglob('cgroup.procs')), limit=10)
        for path in sorted(self.group.rglob('*'), key=lambda item: len(item.parts), reverse=True):
            if path.is_dir():
                path.rmdir()
        self.group.rmdir()
        return dict(forced_cleanup=forced, cgroup_removed=True, init_exit=self.process.returncode)


def parse(out, label, result, expected, *, json_lines=False):
    (out/(label+'.stdout')).write_bytes(result.stdout)
    (out/(label+'.stderr')).write_bytes(result.stderr)
    assert result.returncode == expected, f'{label} failed; inspect private command output'
    if json_lines:
        return [json.loads(row) for row in result.stdout.splitlines() if row.strip()]
    return json.loads(result.stdout)


def assessment(out, label, result, expected, secrets_to_check):
    value = parse(out, label, result, 3)
    assert (value['status'], value['upgrade_allowed'], value['read_only'], value['writes_performed']) == (
        'blocked', False, True, False)
    assert {item['code'] for item in value['blockers']} == expected, f'{label} unexpected blockers'
    assert value['checks'][-1] == {
        'check': 'original_account_intent_config_material_and_service_ownership', 'status': 'verified'}
    assert value['installation']['role'] == 'effective_controller_only'
    assert value['installation']['init'] == 'systemd' and value['installation']['uid'] > 0
    assert len(value['disk']['devices']) == 2 and value['disk']['enough']
    disk_purposes = {frozenset(demand['purpose'] for demand in device['demands'])
                     for device in value['disk']['devices']}
    assert disk_purposes == {
        frozenset({'staging_and_old_program', 'encrypted_backup_and_verified_empty_restore',
                   'database_migration_reserve'}),
        frozenset({'original_profile_tools_and_snapshot', 'migration_copy_scratch'}),
    }
    raw = result.stdout + result.stderr
    assert all(secret not in raw for secret in secrets_to_check), 'private canary leaked into report'
    return {key: value[key] for key in ('status', 'upgrade_allowed', 'read_only', 'writes_performed',
            'checks', 'installation', 'runtime', 'database', 'disk')} | {
                'blockers': [item['code'] for item in value['blockers']], 'exit_code': 3,
                'secret_checks_passed': True}


def protected_values(root):
    values = []
    for name in ('web-key.pem', 'master.key', 'bootstrap.json'):
        path = root/'etc/meshstrata-controller/keys'/name
        if path.is_file():
            original = path.read_bytes().strip()
            values.extend([original, base64.b64encode(original)])
            values.extend(row for row in original.splitlines()
                          if len(row) >= 32 and not row.startswith(b'-----'))
    return values


def offline(root, out, secrets_to_check):
    command('mount', '-o', 'remount,bind,ro', root)
    command('mount', '-o', 'remount,ro', root/'tmp')
    before = qa.snapshot(root)
    result = command(sys.executable, '-B', root/'preflight/main.py',
                     '--source-media', root/'media/source', '--target-media', root/'media/target',
                     '--root', root, check=False, timeout=100)
    value = assessment(out, 'offline', result, BLOCKED | {'CU_LIVE_RUNTIME_NOT_OBSERVED'},
                                  secrets_to_check)
    assert not value['runtime']['verified'] and value['database']['schema'] == 12
    assert not (root/WORK.lstrip('/')).exists()
    after = qa.snapshot(root)
    qa.write(out/'offline-snapshots.json', dict(before=before, after=after))
    assert before == after, 'offline preflight changed selected installation artifacts'
    value['snapshot'] = dict(files=len(before), identical=True, sha256=qa.digest(before))
    return value


def live(root, out, instance, python, secrets_to_check, proof):
    pid = instance.run('systemctl', 'show', UNIT, '--property=MainPID', '--value').stdout.strip()
    assert pid.isdigit() and int(pid) > 1
    observed_executable = instance.run('readlink', f'/proc/{pid.decode()}/exe')
    (out/'live-executable.txt').write_bytes(observed_executable.stdout)
    proof['live_executable_path_matched'] = (observed_executable.stdout ==
        b'/opt/meshstrata-controller/meshstrata-controller\n')
    assert proof['live_executable_path_matched'], 'native process executable path differs from installed path'
    before = qa.snapshot(root)
    result = instance.run('env', 'PYTHONPATH=/live-tools/python:/live-tools/python/lib-dynload',
        *python, '--source-media', '/media/source', '--target-media', '/media/target',
        check=False, timeout=100)
    wal = root/'var/lib/meshstrata-controller/controller.db-wal'
    live_wal = wal.exists() and wal.stat().st_size > 0
    expected = BLOCKED | ({'CU_WAL_COLD_VALIDATION_REQUIRED'} if live_wal else set())
    value = assessment(out, 'live', result, expected, secrets_to_check)
    assert value['runtime']['verified']
    assert value['database']['schema'] == (None if live_wal else 12)
    assert not (root/WORK.lstrip('/')).exists()
    after = qa.snapshot(root)
    differences = sorted(name for name in before.keys() | after.keys() if before.get(name) != after.get(name))
    qa.write(out/'live-snapshots.json', dict(before=before, after=after))
    allowed_changes = {'var/lib/meshstrata-controller/controller.db',
                       'var/lib/meshstrata-controller/controller.db-shm',
                       'var/lib/meshstrata-controller/controller.db-wal'}
    assert set(differences) <= allowed_changes, 'live preflight observed changes outside SQLite state'
    value['snapshot'] = dict(files=len(before), differences=differences,
                             before_sha256=qa.digest(before), after_sha256=qa.digest(after))
    return value


def main(maintenance=None):
    parser = argparse.ArgumentParser(description=maintenance.__doc__ if maintenance else __doc__)
    parser.add_argument('--run', type=Path, required=True)
    parser.add_argument('--offline-only', action='store_true', help='fresh install with stopped preflight only')
    parser.add_argument('--stopped-run', type=Path, help='repeat offline preflight on this runner’s retained stopped root')
    args = parser.parse_args()
    if maintenance and (args.offline_only or args.stopped_run):
        parser.error('maintenance requires a fresh installation and live preflight')
    index = args.run.resolve()
    assert index.parent == REPO/'.local/controllerupgrade' and not index.exists()
    assert os.geteuid() == 0 and os.readlink('/proc/self/ns/mnt') != os.readlink('/proc/1/ns/mnt')
    if not args.stopped_run:
        assert os.access('/sys/fs/cgroup', os.W_OK), 'owned cgroup creation requires approval'
        assert shutil.disk_usage('/tmp').free >= (320 << 20), 'not enough private tmpfs capacity'
    os.umask(0o077)
    index.mkdir(mode=0o700)
    out = Path(tempfile.mkdtemp(prefix='meshstrata-cu-single-', dir='/tmp'))
    base = REPO/'.local/b16service/run1/ubuntu-root'
    assert (base/'.meshstrata-b16service').read_text() == 'ubuntu\n'
    if args.stopped_run:
        prior = args.stopped_run.resolve()
        assert prior.parent == index.parent
        prior_owner = json.loads((prior/'owner.json').read_text())
        assert prior_owner['purpose'] == __doc__
        retained = Path(prior_owner['private_output'])
        assert retained.parent == Path('/tmp') and retained.name.startswith('meshstrata-cu-single-')
        assert not (Path('/sys/fs/cgroup')/retained.name).exists(), 'retained runner cgroup must be gone'
        root = retained/'ubuntu-root'
        evidence = json.loads((prior/'evidence.json').read_text())
        assert evidence.get('shutdown') == dict(forced_cleanup=False, cgroup_removed=True, init_exit=0)
        assert evidence.get('controller_stopped') is True and (root/'.cu-single').is_file()
        qa.write(index/'owner.json', dict(purpose='offline replay', private_output=str(out)))
        with ExitStack() as stack:
            mount_inputs(root, base, stack)
            proof = offline(root, out, protected_values(root))
        qa.write(index/'evidence.json', dict(result='passed', entry_pins=FILE_PINS, offline=proof))
        print(json.dumps(dict(result='passed', private_index=str(index))))
        return

    purpose = 'isolated maintenance rehearsal' if maintenance else __doc__
    qa.write(index/'owner.json', dict(purpose=purpose, private_output=str(out)))
    root = out/'ubuntu-root'
    root.mkdir()
    proof = dict(entry_pins=FILE_PINS, result='failed')
    phase = 'prepare_isolated_root'
    begun = time.monotonic()
    live_error = None
    try:
        with ExitStack() as stack:
            prepare(root, base)
            mount_inputs(root, base, stack)
            pins = json.loads((root/'preflight/profiles.json').read_text())
            for name, path in (('source', qa.SOURCE), ('target', qa.TARGET)):
                for filename, key in [('media.sh', 'entry_sha256'), ('SHA256SUMS', 'media_index_sha256'),
                                      ('MEDIA.json', 'media_json_sha256')]:
                    assert qa.sha(path/filename) == pins[name][key]
            python = None if args.offline_only else bind_python(root, stack)
            phase = 'native_ubuntu_boot'
            instance = Native(root, out)
            try:
                wait(lambda: instance.run('systemctl', 'is-active', 'cu-single.target', check=False,
                                          timeout=5).stdout == b'active\n')
                proof['manager'] = instance.run('systemctl', '--version').stdout.decode().splitlines()[0]
                proof['os_release'] = qa.sha(root/'usr/lib/os-release')
                proof['network_interfaces'] = command('nsenter', '--target', wait(instance.pid), '--net', 'ip', '-o', 'link', 'show').stdout.decode().splitlines()
                assert len(proof['network_interfaces']) == 1 and ': lo:' in proof['network_interfaces'][0]
                status = qa.snapshot(root)
                assert all(status[path] is None for path in qa.SELECTED if 'meshstrata-' in path)
                assert not any((root/'opt').iterdir())
                proof['product_empty_before_install'] = True
                phase = 'formal_media_verify'
                verify = instance.run('sh', '/media/source/media.sh', 'verify', check=False, timeout=90)
                (out/'verify.log').write_bytes(verify.stdout + verify.stderr)
                assert verify.returncode == 0 and b'OFFLINE_MEDIA_VERIFIED' in verify.stdout
                proof['formal_media_verify_exit'] = 0
                phase = 'formal_controller_only_install'
                pin = tls(out/'tls')
                for name in ('ca.pem', 'web.pem', 'web.key'):
                    shutil.copyfile(out/'tls'/name, root/'secure'/name)
                password = secrets.token_urlsafe(36)
                receipts = parse(out, 'install', instance.run(
                    'sh', '/media/source/media.sh', 'svc', 'install', '--role', 'controller-only',
                    '--public-origin', INTERFACE, '--listen', '127.0.0.1:18443',
                    '--control-origin', CONTROL, '--control-listen', '127.0.0.1:18444',
                    '--canary', '127.0.0.1:18445', '--tls-mode', 'import',
                    '--tls-cert-file', '/secure/web.pem', '--tls-key-file', '/secure/web.key',
                    '--web-ca-file', '/secure/ca.pem', '--web-ca-fingerprint', pin,
                    '--admin-input-stdin', '--approve-local-policy',
                    stdin=json.dumps(dict(username='admin', password=password)).encode(),
                    check=False, timeout=100), 0, json_lines=True)
                assert [row.get('state') for row in receipts if 'state' in row] == ['controller_installed']
                receipt = receipts[-1]
                assert receipt['state'] == 'controller_installed'
                exe = root/'opt/meshstrata-controller/meshstrata-controller'
                assert qa.sha(exe) == pins['source']['controller_sha256']
                state_path = root/'etc/meshstrata-controller/install-state.json'
                state = json.loads(state_path.read_bytes())
                assert state['Initialized'] and not state.get('PendingConfig') and not state.get('NodeInstalled')
                assert all(not (root/path).exists() for path in qa.SELECTED if 'meshstrata-node' in path)
                proof['install'] = dict(exit_code=0, requested_role='controller-only', state=receipt['state'],
                    initialized=True, node_installed=False, installed_binary_sha256=qa.sha(exe),
                    install_state_sha256=qa.sha(state_path))
                phase = 'https_readiness'
                health = command('nsenter', '--target', wait(instance.pid), '--net', 'curl',
                                 '--noproxy', '*', '--fail', '--silent', '--show-error', '--cacert', out/'tls/ca.pem',
                                      '--max-time', '10', '--write-out', '\\n%{http_code}', INTERFACE+'/readyz', check=False)
                (out/'https.log').write_bytes(health.stdout + health.stderr)
                assert health.returncode == 0 and health.stdout.endswith(b'\n200')
                proof['https_readyz'] = 200
                secrets_to_check = [password.encode(), *protected_values(root)]
                if not args.offline_only:
                    phase = 'read_only_live_preflight'
                    try:
                        proof['live'] = live(root, out, instance, python, secrets_to_check, proof)
                    except (AssertionError, OSError, ValueError, subprocess.SubprocessError) as error:
                        live_error = error
                        proof['live_preflight_failed'] = True
                        (out/'live-error.log').write_text(traceback.format_exc())
                if maintenance and live_error is None:
                    phase = 'isolated_maintenance'
                    proof['maintenance'] = maintenance(instance, root, out, password)
                    report = json.dumps(proof['maintenance']).encode()
                    assert all(secret not in report for secret in secrets_to_check)
                phase = 'native_controller_stop'
                instance.run('systemctl', 'stop', UNIT, timeout=35)
                state = instance.run('systemctl', 'show', UNIT, '--property=ActiveState,MainPID', timeout=10)
                assert set(state.stdout.splitlines()) == {b'ActiveState=inactive', b'MainPID=0'}
                proof['controller_stopped'] = True
            finally:
                proof['shutdown'] = instance.shutdown()
            assert proof['shutdown'] == dict(forced_cleanup=False, cgroup_removed=True, init_exit=0)
            phase = 'stopped_read_only_offline_preflight'
            proof['offline'] = offline(root, out, secrets_to_check)
            if live_error is not None:
                phase = 'read_only_live_preflight'
                raise live_error
        proof['result'] = 'passed'
    except BaseException:
        proof['failed_phase'] = phase
        (out/'error.log').write_text(traceback.format_exc())
        raise
    finally:
        proof['elapsed_seconds'] = round(time.monotonic() - begun, 3)
        qa.write(index/'evidence.json', proof)
        print(json.dumps(dict(result=proof['result'], private_index=str(index), phase=phase)))
        # Only the standalone test retains its formal installation for stopped replay.
        mounted = [row.split()[4] for row in Path('/proc/self/mountinfo').read_text().splitlines()]
        safe_to_clean = (not (Path('/sys/fs/cgroup')/out.name).exists() and
                         not any(Path(path).is_relative_to(root) for path in mounted))
        if (maintenance or 'install' not in proof) and safe_to_clean and root.exists():
            shutil.rmtree(root)
        shutil.rmtree(out/'tls', ignore_errors=True)
        if maintenance:
            assert not root.exists(), 'maintenance root still present'


if __name__ == '__main__':
    main()
