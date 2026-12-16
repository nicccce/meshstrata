#!/usr/bin/env python3
"""Bounded read-only /proc observation for an OWN coredeploy Alpine instance.

Does not run rc-service, touch OpenRC state, connect to HTTPS, signal a process,
or start another instance. The runtime owner supplies the live init identity.
"""
import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path
import stat
import time


def digest(data):
    return hashlib.sha256(data).hexdigest()


def status(pid):
    proc = Path('/proc') / str(pid)
    raw = (proc / 'stat').read_text()
    fields = raw.rsplit(')', 1)[1].split()
    values = dict(line.split(':', 1) for line in (proc / 'status').read_text().splitlines() if ':' in line)
    out = {'pid': pid, 'state': fields[0], 'ppid': int(fields[1]), 'start': fields[19]}
    for key in ['Uid', 'Gid', 'NSpid', 'NSpgid', 'NSsid', 'SigPnd', 'ShdPnd', 'SigBlk', 'SigIgn', 'SigCgt']:
        if key in values:
            out[key] = values[key].strip()
    out['namespaces'] = {n: os.readlink(proc / 'ns' / n) for n in ['pid', 'mnt', 'net', 'cgroup']}
    return out


def file_info(path, number=False):
    try:
        s = path.lstat()
        out = {'exists': True, 'inode': s.st_ino, 'device': s.st_dev, 'uid': s.st_uid,
               'gid': s.st_gid, 'mode': oct(s.st_mode & 0o7777), 'size': s.st_size}
        if stat.S_ISLNK(s.st_mode):
            out['link'] = os.readlink(path)
        elif number and stat.S_ISREG(s.st_mode):
            raw = path.read_bytes()[:256]
            value = raw.strip()
            if value.isdigit():
                out['number'] = int(value)
            else:
                out['unparsed_sha256'] = digest(raw)
        return out
    except FileNotFoundError:
        return {'exists': False}
    except OSError as e:
        return {'error': type(e).__name__}


def observe(root, init_pid, service, hashes):
    magic = Path('/proc') / str(init_pid) / 'root'
    init = status(init_pid)
    identities = []
    for p in Path('/proc').iterdir():
        if not p.name.isdigit():
            continue
        try:
            if Path(os.readlink(p / 'root')) != root:
                continue
            exe = os.readlink(p / 'exe')
            name = Path(exe).name
            if name not in ['supervise-daemon', 'meshstrata-controller', 'meshstrata-agent']:
                continue
            argv = (p / 'cmdline').read_bytes().split(b'\0')
            # Do not expose argument values; only identify the fixed supervisor's role.
            if name == 'supervise-daemon' and service.encode() not in argv:
                continue
            out = status(int(p.name))
            st = (p / 'exe').stat()
            key = (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns)
            if key not in hashes:
                with (p / 'exe').open('rb') as f:
                    hashes[key] = hashlib.file_digest(f, 'sha256').hexdigest()
            out.update(exe=exe, exe_sha256=hashes[key], argv_sha256=digest(b'\0'.join(argv)))
            out['fds'] = {}
            for fd in (p / 'fd').iterdir():
                try:
                    target = os.readlink(fd)
                    if target.startswith(('socket:[', 'pipe:[')) or fd.name in ['0', '1', '2']:
                        out['fds'][fd.name] = target
                except OSError:
                    pass
            identities.append(out)
        except (OSError, ValueError, KeyError):
            continue  # A process can legitimately exit between these read-only samples.
    state = magic / 'run/openrc'
    files = {'pidfile': file_info(magic / ('run/' + service + '.pid'), number=True)}
    for folder in ['started', 'starting', 'stopping', 'inactive', 'failed', 'crashed']:
        files[folder] = file_info(state / folder / service)
    # These are fixed OpenRC metadata names. Do not dump argv/env or arbitrary option data.
    option_names = ['child_pid', 'start_time', 'respawn_delay', 'respawn_period', 'respawn_max',
                    'respawn_delay_step', 'respawn_delay_cap']
    files['options'] = {n: file_info(state / 'options' / service / n, number=True) for n in option_names}
    files['supervise_fifo'] = file_info(state / ('supervise-' + service + '.ctl'))
    sockets = []
    owned = {fd: p['pid'] for p in identities if Path(p['exe']).name == 'meshstrata-controller'
             for fd in p['fds'].values() if fd.startswith('socket:[')}
    for protocol in ['tcp', 'tcp6']:
        try:
            for line in (Path('/proc') / str(init_pid) / 'net' / protocol).read_text().splitlines()[1:]:
                cols = line.split()
                if len(cols) >= 10 and cols[3] == '0A' and ('socket:[' + cols[9] + ']') in owned:
                    sockets.append({'protocol': protocol, 'local_hex': cols[1], 'inode': cols[9],
                                    'controller_host_pid': owned['socket:[' + cols[9] + ']']})
        except OSError:
            pass
    return {'at': datetime.datetime.now(datetime.timezone.utc).isoformat(), 'init': init,
            'processes': identities, 'openrc_files': files, 'controller_listen_sockets': sockets}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--init-pid', type=int, required=True)
    p.add_argument('--init-start', required=True)
    p.add_argument('--root', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--samples', type=int, default=90)
    p.add_argument('--interval', type=float, default=1)
    a = p.parse_args()
    root = a.root.resolve()
    assert root.parent.parent == Path('/tmp') and root.parent.name.startswith('meshstrata-coredeploy-')
    assert root.name == 'alpine-root' and root == Path(os.readlink('/proc/' + str(a.init_pid) + '/root'))
    marker = json.loads((root / '.meshstrata-coredeploy').read_text())
    assert marker['platform'] == 'alpine' and marker['case'] == 'alpine'
    initial = status(a.init_pid)
    assert initial['start'] == a.init_start and initial['NSpid'].split()[-1] == '1'
    assert 1 <= a.samples <= 300 and 0.25 <= a.interval <= 2
    output = a.output.absolute()
    parent = output.parent.stat()
    assert parent.st_uid == os.geteuid() and parent.st_mode & 0o077 == 0
    hashes = {}
    with output.open('x', encoding='utf-8') as f:
        os.chmod(output, 0o600)
        for index in range(a.samples):
            if status(a.init_pid)['start'] != a.init_start:
                raise RuntimeError('original init identity changed; stop observation')
            row = observe(root, a.init_pid, 'meshstrata-controller', hashes)
            row['sample'] = index
            f.write(json.dumps(row) + '\n')
            f.flush()
            if index + 1 < a.samples:
                time.sleep(a.interval)


if __name__ == '__main__':
    main()
