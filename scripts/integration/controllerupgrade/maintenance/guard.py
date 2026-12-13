"""Hold the B17 installer lock and quiesce an owned CU single Controller."""

from contextlib import contextmanager
import errno
import fcntl
import os
from pathlib import Path
import re
import secrets
import stat
import time


UNIT = 'meshstrata-controller.service'
FRAGMENT = '/etc/systemd/system/' + UNIT
BINARY = '/opt/meshstrata-controller/meshstrata-controller'
LOCK = 'meshstrata-controller-install.lock'
DROPIN_DIR = UNIT + '.d'
DIR = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
RESTRICTED = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW


def require(value, message):
    if not value:
        raise RuntimeError(message)


def guest(instance, *args, timeout=15, expected=0):
    result = instance.run(*args, check=False, timeout=timeout)
    require(result.returncode == expected, f'isolated Controller command failed: {args[0]}')
    return result.stdout.decode().strip()


@contextmanager
def runtime_directory(instance, root):
    root = Path(root).resolve(strict=True)
    require(root.name == 'ubuntu-root' and root.parent.parent == Path('/tmp') and
            root.parent.name.startswith('meshstrata-cu-single-'),
            'maintenance requires an owned single Controller root')
    marker = (root / '.cu-single').lstat()
    require(stat.S_ISREG(marker.st_mode) and marker.st_uid == 0 and
            root.samefile(instance.root), 'isolated Controller root marker mismatch')
    pid = str(instance.pid())
    require(pid.isdecimal() and int(pid) > 1, 'isolated Controller systemd PID unavailable')
    proc = Path('/proc') / pid
    require((proc / 'root').samefile(root) and (proc / 'comm').read_text().strip() == 'systemd' and
            all(not (proc / 'ns' / name).samefile(Path('/proc/self/ns') / name)
                for name in ('mnt', 'net', 'pid')), 'maintenance target is outside the guest namespaces')
    guest_root = proc / 'root'
    require((guest_root / '.cu-single').samefile(root / '.cu-single'),
            'isolated Controller root marker mismatch')
    fd = os.open(guest_root / 'run', DIR)
    try:
        run = os.fstat(fd)
        require(not any(os.path.samestat(run, path.stat()) for path in (Path('/run'), root / 'run')),
                'maintenance requires the guest runtime mount')
        require(guest(instance, 'stat', '-Lc', '%d:%i', '/run') == f'{run.st_dev}:{run.st_ino}',
                'guest runtime mount mismatch')
        yield fd
    finally:
        os.close(fd)


@contextmanager
def installer_lock(instance, runtime):
    fd = os.open(LOCK, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600, dir_fd=runtime)
    try:
        entry = os.fstat(fd)
        require(stat.S_ISREG(entry.st_mode) and stat.S_IMODE(entry.st_mode) == 0o600 and
                entry.st_uid == 0 and entry.st_nlink == 1, 'B17 installer lock ownership mismatch')
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            if exc.errno in (errno.EACCES, errno.EAGAIN):
                raise RuntimeError('B17_INSTALL_BUSY') from exc
            raise
        require(guest(instance, 'stat', '-Lc', '%d:%i', '/run/' + LOCK) ==
                f'{entry.st_dev}:{entry.st_ino}', 'B17 installer lock inode mismatch')
        # The second open in the guest must be refused while our descriptor is alive.
        guest(instance, 'flock', '-n', '-E', '99', '/run/' + LOCK, '/bin/true', expected=99)
        yield
    finally:
        os.close(fd)


def service(instance):
    fields = ('FragmentPath,DropInPaths,ActiveState,SubState,MainPID,ControlPID,'
              'ConditionResult,Result')
    rows = guest(instance, 'systemctl', 'show', '--all', '--property=' + fields, UNIT).splitlines()
    return dict(row.split('=', 1) for row in rows)


def sha(instance, path):
    output = guest(instance, 'sha256sum', '--', path)
    digest, _, _ = output.partition(' ')
    require(re.fullmatch(r'[a-f0-9]{64}', digest), 'could not hash the original Controller binary')
    return digest


def show_running(state):
    pid = state.get('MainPID', '')
    return (state.get('ActiveState') == 'active' and state.get('SubState') == 'running' and
            pid.isdecimal() and int(pid) > 1)


def installed_process_digest(instance, state):
    require(show_running(state), 'original Controller service is not running')
    executable = '/proc/' + state['MainPID'] + '/exe'
    require(guest(instance, 'readlink', executable) == BINARY, 'Controller running binary path mismatch')
    return sha(instance, executable)


def verify_offline(instance):
    state = service(instance)
    require(state.get('ActiveState') == 'inactive' and state.get('SubState') == 'dead' and
            state.get('MainPID') == state.get('ControlPID') == '0' and
            state.get('Result') == 'success', 'Controller service did not stop cleanly')
    pids = guest(instance, 'sh', '-ec', '''
        for entry in /proc/[0-9]*/exe; do
            exe=$(readlink "$entry" 2>/dev/null) || continue
            case "$exe" in "$1"|"$1 (deleted)") printf '%s\n' "$entry";; esac
        done
    ''', '--', BINARY)
    require(not pids, 'Controller executable still has a running process')
    for table in ('/proc/net/tcp', '/proc/net/tcp6'):
        rows = guest(instance, 'cat', table).splitlines()
        require(rows and rows[0].split()[:2] == ['sl', 'local_address'],
                'could not read the guest TCP listener table')
        for row in rows[1:]:
            columns = row.split()
            port = int(columns[1].rsplit(':', 1)[1], 16)
            require(columns[3] != '0A' or port not in (18443, 18444),
                    'Controller TCP listeners remained open')
    return state


@contextmanager
def start_restriction(runtime):
    token = secrets.token_hex(12)
    name = '90-cu-maintenance-' + token + '.conf'
    gate = '/run/meshstrata-cu-maintenance-' + token
    path = '/run/systemd/system/' + DROPIN_DIR + '/' + name
    systemd = os.open('systemd', DIR, dir_fd=runtime)
    try:
        system = os.open('system', DIR, dir_fd=systemd)
        try:
            created = False
            try:
                os.mkdir(DROPIN_DIR, mode=0o755, dir_fd=system)
                created = True
            except FileExistsError:
                pass
            try:
                directory = os.open(DROPIN_DIR, DIR, dir_fd=system)
                try:
                    fd = os.open(name, RESTRICTED, 0o644, dir_fd=directory)
                    try:
                        content = f'[Unit]\nConditionPathExists={gate}\n'.encode()
                        require(os.write(fd, content) == len(content), 'short write of maintenance drop-in')
                        os.close(fd)
                        fd = None
                        yield path, gate
                    finally:
                        if fd is not None:
                            os.close(fd)
                        os.unlink(name, dir_fd=directory)
                finally:
                    os.close(directory)
            finally:
                if created:
                    try:
                        os.rmdir(DROPIN_DIR, dir_fd=system)
                    except OSError as exc:
                        if exc.errno != errno.ENOTEMPTY:
                            raise
        finally:
            os.close(system)
    finally:
        os.close(systemd)


def restart(instance, digest, proof):
    guest(instance, 'systemctl', 'daemon-reload', timeout=45)
    state = service(instance)
    require(state.get('FragmentPath') == FRAGMENT and state.get('DropInPaths') == '',
            'original Controller unit configuration was not restored')
    proof['start_restriction_removed'] = True
    require(sha(instance, BINARY) == digest, 'installed Controller binary changed during maintenance')
    guest(instance, 'systemctl', 'start', UNIT, timeout=45)
    deadline = time.monotonic() + 10
    while True:
        try:
            running_digest = installed_process_digest(instance, service(instance))
            break
        except RuntimeError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.1)
    require(running_digest == digest, 'restarted Controller executable digest differs from the original')
    proof['original_service_restored'] = True
    proof['original_binary_verified'] = True


@contextmanager
def fenced(instance, root, out):
    """Yield public proof while the original Controller is offline.

    Ports 18443 and 18444 are the fixed CU single harness listeners. The proof
    updates in place on restoration. No guest command output is written to out.
    """
    proof = {}
    with runtime_directory(instance, root) as runtime, installer_lock(instance, runtime):
        proof['installer_lock_verified'] = True
        state = service(instance)
        require(state.get('FragmentPath') == FRAGMENT and state.get('DropInPaths') == '',
                'expected the original B17 Controller unit without drop-ins')
        digest = installed_process_digest(instance, state)
        require(sha(instance, BINARY) == digest, 'installed and running Controller binaries differ')
        try:
            with start_restriction(runtime) as (dropin, gate):
                guest(instance, 'test', '!', '-e', gate)
                guest(instance, 'systemctl', 'daemon-reload', timeout=45)
                require(service(instance).get('DropInPaths') == dropin,
                        'systemd did not load the maintenance drop-in')
                guest(instance, 'systemctl', 'stop', UNIT, timeout=45)
                verify_offline(instance)
                proof['controller_stopped_cleanly'] = True
                guest(instance, 'systemctl', 'start', UNIT, timeout=45)
                require(verify_offline(instance).get('ConditionResult') == 'no',
                        'systemd did not skip the Controller start because of the maintenance condition')
                proof.update(start_blocked=True, controller_pid_absent=True, controller_ports_closed=True)
                yield proof
                require(verify_offline(instance).get('DropInPaths') == dropin,
                        'Controller maintenance drop-in changed during maintenance')
        finally:
            restart(instance, digest, proof)
    proof['installer_lock_released'] = True
