#!/usr/bin/env python3
"""Own minimal Alpine stdin probe; no OpenRC boot, identities or QA state."""
import argparse
import contextlib
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

sys.dont_write_bytecode = True
from namespace_input import run_namespace

ROOT = Path(__file__).resolve().parents[3]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--private-root', type=Path, required=True)
    p.add_argument('--evidence', type=Path, required=True)
    a = p.parse_args()
    root = a.private_root.resolve()
    assert os.geteuid() == 0 and root.parent == Path('/tmp')
    assert root.name.startswith('meshstrata-setuprenew-transport-') and not root.exists()
    os.umask(0o022)
    root.mkdir(mode=0o755)
    for name in ['bin', 'lib', 'proc', 'dev', 'etc']:
        (root / name).mkdir(mode=0o755)
    (root / 'etc/passwd').write_text('root:x:0:0:root:/:/bin/sh\nmeshstrata-node:x:10000:10000:test:/:/bin/sh\n')
    (root / 'etc/group').write_text('root:x:0:\nmeshstrata-node:x:10000:\n')
    (root / 'config.json').write_text('{"state_dir":"/state"}')
    for name in ['agent', 'dev/null']:
        (root / name).touch(mode=0o755)
    choices = dict(protocol='vless', listen_address='127.0.0.1', requested_port=0,
        pool_first=19000, pool_last=19003, advertise_host='127.0.0.1', reality_destination='127.0.0.1:19443',
        server_names=['test.local'], dns=dict(bootstrap=['127.0.0.1'], resolvers=['127.0.0.1'], ipv6=False),
        canary=dict(host='127.0.0.1', port=19444), allowed_next_nodes=[])
    digest = hashlib.sha256(json.dumps(choices, separators=(',', ':')).encode()).hexdigest()
    plan = dict(contract='meshstrata.setup.v1', node_id='node_' + '1' * 32, node_revision=2,
                plan=dict(id='setup_' + '2' * 32, revision=3, digest=digest),
                expires_at='2000-01-01T00:00:00Z', choices=choices)
    raw = json.dumps(dict(contract='meshstrata.setup.v1', plan=plan, enrollment_token='')).encode()
    base = ROOT / '.local/b16service/run1/alpine-root'
    agent = ROOT / '.local/b16rc-delivery/meshstrata-b16-local-rc1/roles/node/meshstrata-agent'
    with agent.open('rb') as f:
        assert hashlib.file_digest(f, 'sha256').hexdigest() == '18e89436d9576c73edd49615532cd08f3fc3073028d28e3ee8a2b88606981e87'
    cg = Path('/sys/fs/cgroup') / ('meshstrata-renew-stdin-' + str(os.getpid()))
    cg.mkdir()
    (cg / 'pids.max').write_text('48')
    (cg / 'memory.max').write_text(str(128 << 20))
    body = '''set -eu
mount --make-rprivate /
mount --bind "$2/bin" "$1/bin"
mount -o remount,bind,ro "$1/bin"
mount --bind "$2/lib" "$1/lib"
mount -o remount,bind,ro "$1/lib"
mount --bind "$3" "$1/agent"
mount -o remount,bind,ro "$1/agent"
mount --bind /dev/null "$1/dev/null"
while read -r key rest; do
 if [ "$key" = NSpid: ]; then
  set -- "$1" "$2" "$3" $rest
  printf '%s\n' "$4" > "$1/init-host-pid"
  break
 fi
done </proc/self/status
mount -t proc proc "$1/proc"
exec chroot "$1" /bin/sleep 120
'''

    def child_group():
        (cg / 'cgroup.procs').write_text(str(os.getpid()))

    child = subprocess.Popen(['unshare', '--mount', '--pid', '--fork', '--kill-child=KILL', '--uts', '--ipc',
        '--net', '--cgroup', '/bin/bash', '-c', body, '--', str(root), str(base), str(agent)],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, preexec_fn=child_group, start_new_session=True)
    records = {}
    try:
        for _ in range(100):
            if (root / 'init-host-pid').exists():
                pid = int((root / 'init-host-pid').read_text())
                with contextlib.suppress(OSError):
                    if os.readlink('/proc/' + str(pid) + '/root') == str(root):
                        break
            if child.poll() is not None:
                raise RuntimeError('own namespace preparation failed')
            time.sleep(0.05)
        else:
            raise RuntimeError('own namespace unavailable')
        ns = ['nsenter', '--join-cgroup', '--target', str(pid), '--mount', '--net', '--pid', '--uts', '--ipc',
              '--cgroup', '--root=/proc/' + str(pid) + '/root', '--wd=/proc/' + str(pid) + '/root']
        gate = ['/bin/sh', '-c', 'test -f /config.json && exec "$@"', '--']
        run_agent = ['/bin/su', '-s', '/bin/sh', '-c', '/agent setup -config /config.json -input-stdin', 'meshstrata-node']

        def record(label, v):
            error = None
            if v.stderr:
                error = json.loads(v.stderr.splitlines()[-1]).get('error')
            records[label] = dict(exit_code=v.returncode, received_bytes=len(v.stdout),
                input_matches=v.stdout == raw, stdout_sha256=hashlib.sha256(v.stdout).hexdigest(), code=error)

        for label, prefix, command, expected_bytes, code in [
            ('join-cat', ns, ['/bin/cat'], 0, None),
            ('join-su-agent', ns, run_agent, 0, 'SETUP_LOCAL_MISMATCH'),
            ('no-join-cat', [x for x in ns if x != '--join-cgroup'], ['/bin/cat'], len(raw), None),
            ('join-no-fork-cat', [ns[0], '--no-fork', *ns[1:]], ['/bin/cat'], 0, None),
        ]:
            v = subprocess.run(prefix + gate + command, input=raw, capture_output=True, timeout=15, start_new_session=True)
            record(label, v)
            assert len(v.stdout) == expected_bytes and records[label]['code'] == code
        for label, command in [('preserved-pipe-cat', ['/bin/cat']), ('preserved-pipe-su-agent', run_agent)]:
            v = run_namespace(ns, gate + command, raw, timeout=15)
            record(label, v)
            if label.endswith('cat'):
                assert v.returncode == 0 and v.stdout == raw
            else:
                assert v.returncode == 1 and records[label]['code'] == 'SETUP_PLAN_STALE'
        v = run_namespace(ns, gate + run_agent, b'', timeout=15)
        record('empty-still-rejected', v)
        assert v.returncode == 1 and records['empty-still-rejected']['code'] == 'SETUP_LOCAL_MISMATCH'
        assert not (root / 'state').exists()
    finally:
        child.terminate()
        try:
            child.wait(timeout=5)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()
        for _ in range(50):
            if not (cg / 'cgroup.procs').read_text().strip():
                break
            time.sleep(0.05)
        assert not (cg / 'cgroup.procs').read_text().strip(), 'own namespace cleanup incomplete'
        cg.rmdir()
    result = dict(result='pass', cases=records, input_bytes=len(raw), input_sha256=hashlib.sha256(raw).hexdigest(),
        nsenter_version=subprocess.check_output(['nsenter', '--version']).decode().strip(),
        scope='own minimal Alpine musl/BusyBox/Agent stdin only; no OpenRC, identities or Controller connection',
        owned_namespace_and_cgroup_stopped=True)
    a.evidence.write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps({'result': 'pass', 'cases': len(records), 'input_bytes': len(raw)}))


if __name__ == '__main__':
    main()
