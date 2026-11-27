#!/usr/bin/env python3
"""Linux Unix-peer evidence. Persist facts before strict ownership judgment.

No RPC response, config, argv, launch token or secret is returned publicly.
Journal and optional authenticated response belong in a private 0700 root.
"""
import contextlib
import datetime
import hashlib
import http.client
import json
import os
from pathlib import Path
import socket
import stat
import struct
import time


def stamp():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def persist(path, value):
    path = Path(path)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with path.open('a') as f:
        os.chmod(path, 0o600)
        f.write(json.dumps(value, sort_keys=True) + '\n')
        f.flush()
        os.fsync(f.fileno())


def identity(pid):
    p = Path('/proc') / str(pid)
    out = {'pid': pid}
    try:
        fields = (p/'stat').read_text().rsplit(')', 1)[1].split()
        status = dict(line.split(':', 1) for line in (p/'status').read_text().splitlines() if ':' in line)
        exe = os.readlink(p/'exe')
        st = (p/'exe').stat()
        argv = (p/'cmdline').read_bytes()
        out.update(start=fields[19], state=fields[0], ppid=int(fields[1]),
                   tgid=int(status['Tgid']), uid=list(map(int, status['Uid'].split())),
                   gid=list(map(int, status['Gid'].split())), exe=exe,
                   exe_device=st.st_dev, exe_inode=st.st_ino, argv_sha256=digest(argv))
        out['socket_fds'] = {}
        for fd in (p/'fd').iterdir():
            with contextlib.suppress(OSError):
                target = os.readlink(fd)
                if target.startswith('socket:['): out['socket_fds'][fd.name] = target[8:-1]
        out['thread_ids'] = sorted(int(t.name) for t in (p/'task').iterdir())
        out['namespaces'] = {n: os.readlink(p/'ns'/n) for n in ('pid', 'net', 'mnt', 'user')}
        out['end_start'] = (p/'stat').read_text().rsplit(')', 1)[1].split()[19]
    except OSError as e:
        out['error'] = {'class': type(e).__name__, 'errno': e.errno}
    return out


def api_stat(path):
    try:
        s = Path(path).lstat()
        return dict(device=s.st_dev, file_inode=s.st_ino, uid=s.st_uid, gid=s.st_gid,
                    mode=s.st_mode, is_socket=stat.S_ISSOCK(s.st_mode), mtime_ns=s.st_mtime_ns, ctime_ns=s.st_ctime_ns)
    except OSError as e:
        return dict(error=type(e).__name__, errno=e.errno)


def unix_rows(path):
    rows = []
    for line in Path('/proc/net/unix').read_text().splitlines()[1:]:
        cols = line.split(maxsplit=7)
        if len(cols) == 8 and cols[7] == str(path):
            rows.append(dict(flags=cols[3], type=cols[4], state=cols[5], socket_inode=cols[6]))
    return rows


def candidates(binary, state):
    out = []
    for p in Path('/proc').iterdir():
        if not p.name.isdigit(): continue
        try:
            if os.readlink(p/'exe') != str(binary): continue
            args = (p/'cmdline').read_bytes().rstrip(b'\0').decode().split('\0')
            if '-f' not in args: continue
            cfg = Path(args[args.index('-f')+1])
            if cfg.is_relative_to(state): out.append(identity(int(p.name)))
        except (OSError, ValueError): continue
    return sorted(out, key=lambda x: x['pid'])


def owned_expected(state, binary):
    records = list(Path(state).rglob('kernel-process.json'))
    if len(records) != 1: raise ValueError('expected exactly one owned launch record')
    raw = records[0].read_bytes()
    v = json.loads(raw)
    return dict(pid=v['PID'], start=v['Start'], exe=str(binary), exe_device=v['Device'],
                exe_inode=v['Inode'], argv_sha256=digest(('\0'.join([str(binary)]+v['Args'])+'\0').encode()),
                record_sha256=digest(raw))


def observe(path, expected, journal, phase, *, binary=None, state=None, config=None):
    """Return failure too. First fsync facts, then judge; never accept UID alone.

    A changing/unlinked path or ambiguous listener is rejected conservatively.
    This is a diagnostic sample, not an atomic security authorization primitive.
    """
    out = dict(phase=phase, started=stamp(), monotonic_ns=time.monotonic_ns(),
               expected=expected, path=str(path), before=identity(expected['pid']),
               file_before=api_stat(path), unix_before=unix_rows(path),
               candidates=candidates(binary, state) if binary and state else None)
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    sock.settimeout(3)
    try:
        out['connect_started'] = stamp()
        sock.connect(str(path))
        out['connect_ended'] = stamp()
        pid, uid, gid = struct.unpack('3i', sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
        out['peer'] = dict(pid=pid, uid=uid, gid=gid)
        out['peer_identity'] = identity(pid)
    except OSError as e:
        out['connect_error'] = dict(error=type(e).__name__, errno=e.errno)
    out.update(after=identity(expected['pid']), file_after=api_stat(path), unix_after=unix_rows(path), observed_at=stamp())
    persist(journal, dict(event='facts_before_judgment', **out))
    reasons = []
    a, b = out['before'], out['after']
    for key in ('pid', 'start', 'exe', 'exe_device', 'exe_inode', 'argv_sha256'):
        if any(v.get(key) != expected.get(key) for v in (a, b)): reasons.append('EXPECTED_'+key.upper())
    if any(v.get('start') != v.get('end_start') or 'error' in v or v.get('state') in ('Z', 'X') for v in (a, b)):
        reasons.append('EXPECTED_UNSTABLE')
    if out.get('peer', {}).get('pid') != expected['pid']: reasons.append('PEER_PID_MISMATCH')
    if out.get('peer_identity', {}).get('start') != expected['start']: reasons.append('PEER_START_MISMATCH')
    if not out['file_before'].get('is_socket') or out['file_before'] != out['file_after']: reasons.append('PATH_CHANGED_OR_INVALID')
    listeners = [r for r in out['unix_after'] if r['flags'] == '00010000' and r['type'] == '0001']
    if len(listeners) != 1: reasons.append('LISTENER_AMBIGUOUS_OR_MISSING')
    if not listeners or listeners[0]['socket_inode'] not in b.get('socket_fds', {}).values(): reasons.append('LISTENER_FD_NOT_OWNED')
    if out['candidates'] is not None and [v['pid'] for v in out['candidates']] != [expected['pid']]: reasons.append('CANDIDATES_NOT_UNIQUE')
    out['ownership_accepted'] = not reasons
    out['codes'] = reasons
    # Authenticated RPC occurs only after the ownership facts have been saved.
    if not reasons and config:
        try:
            secret = json.loads(Path(config).read_bytes())['secret']
            conn = http.client.HTTPConnection('mihomo', timeout=3)
            conn.sock = sock
            conn.request('GET', '/proxies', headers={'Authorization': 'Bearer '+secret})
            response = conn.getresponse()
            body = response.read(1024*1024+1)
            private = Path(journal).with_suffix('.'+phase+'.rpc.json')
            persist(private, dict(status=response.status, body_base64=__import__('base64').b64encode(body).decode()))
            out['rpc'] = dict(status=response.status, bytes=len(body), sha256=digest(body))
            if response.status != 200 or len(body) > 1024*1024: out['codes'].append('RPC_FAILED')
            conn.close()
        except (OSError, ValueError, http.client.HTTPException) as e:
            out['codes'].append('RPC_ERROR_'+type(e).__name__)
    sock.close()
    out['accepted'] = not out['codes']
    out['ended'] = stamp()
    persist(journal, dict(event='judgment', **out))
    return out


def summary(out):
    return {k: out[k] for k in ('phase', 'expected', 'peer', 'started', 'connect_started', 'connect_ended', 'ended', 'accepted', 'codes') if k in out} | {
        'file_inode': out['file_after'].get('file_inode'), 'unix_rows': out['unix_after'],
        'expected_socket_fds': out['after'].get('socket_fds', {}), 'rpc': out.get('rpc')}


if __name__ == '__main__':
    import argparse
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--state', type=Path, required=True)
    p.add_argument('--binary', type=Path, required=True)
    p.add_argument('--journal', type=Path, required=True)
    p.add_argument('--phase', required=True)
    args = p.parse_args()
    os.umask(0o077)
    expected = owned_expected(args.state, args.binary.resolve())
    row = observe(args.state/'runtime/api/m.sock', expected, args.journal, args.phase,
                  binary=args.binary.resolve(), state=args.state)
    print(json.dumps(summary(row)))
    raise SystemExit(0 if row['accepted'] else 1)
