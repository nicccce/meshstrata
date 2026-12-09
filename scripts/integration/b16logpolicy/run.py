#!/usr/bin/env python3
"""Independent B16 log-policy HTTPS and real-file acceptance; never builds or writes Git."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import shutil
import sys
import tempfile
import threading
import time

sys.dont_write_bytecode = True
from preflight import ROOT, FILES, capacity, inspect


def write(path, value):
    path.write_text(json.dumps(value, indent=2) + '\n')
    path.chmod(0o600)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--preflight', action='store_true')
    mode.add_argument('--run', type=Path)
    parser.add_argument('--inside', action='store_true')
    parser.add_argument('--backend-ready', type=Path)
    parser.add_argument('--focus', choices=('all', 'expiry'), default='all')
    parser.add_argument('--allow-built-candidate', action='store_true',
                        help='Use final fixed bytes explicitly authorized for QA while producer smoke is pending')
    args = parser.parse_args()
    if args.inside:
        from execute import execute
        return execute(args.run.resolve())
    if args.backend_ready:
        FILES['backend'] = args.backend_ready.resolve()
    state, inputs = inspect(args.allow_built_candidate)
    print(json.dumps(state), flush=True)
    if inputs is None:
        return 3
    inputs['focus'] = args.focus
    if args.preflight:
        return 0
    available = capacity()['free_bytes']
    # Roles are reused read-only. Browser profiles use private RAM storage;
    # /tmp needs <4 MiB of service state plus 16 MiB headroom over a 32 MiB floor.
    # Root writes are only small handoff/index/results (<256 KiB budget).
    ram = os.statvfs('/dev/shm')
    available['browser_ram'] = ram.f_bavail * ram.f_frsize
    required = dict(root=16 << 20, tmp=48 << 20, browser_ram=64 << 20)
    if any(available[name] < value for name, value in required.items()):
        record = dict(status='insufficient_capacity_before_start', product_started=False,
            product_pass=False, product_failure=False, available_bytes=available,
            missing_bytes={name: max(0, value - available[name]) for name, value in required.items()})
        write(ROOT / '.local/b16-log-policy-qa.json', record)
        print(json.dumps(record), flush=True)
        return 4
    index = args.run.resolve()
    assert index.parent == ROOT / '.local/b16logpolicy' and not index.exists()
    os.umask(0o077)
    index.mkdir(mode=0o700, parents=True)
    out = Path(tempfile.mkdtemp(prefix='meshstrata-b16logpolicy-', dir='/tmp'))
    write(index / 'owner.json', dict(purpose='independent log policy acceptance', out=str(out), index=str(index)))
    (out / 'owner.json').write_bytes((index / 'owner.json').read_bytes())
    browser_temp = Path(tempfile.mkdtemp(prefix='meshstrata-b16logpolicy-', dir='/dev/shm'))
    (browser_temp / 'owner.json').write_bytes((index / 'owner.json').read_bytes())
    (index / 'private-output').write_text(str(out) + '\n')
    write(index / 'input.json', dict(out=str(out), inputs=inputs, browser_temp=str(browser_temp),
                                   host_net=os.readlink('/proc/self/ns/net')))
    for name, path in inputs['files'].items():
        (index / (name + '-handoff')).write_bytes(Path(path).read_bytes())
    group = Path('/sys/fs/cgroup') / ('meshstrata-b16logpolicy-' + str(time.monotonic_ns()))
    group.mkdir()
    (index / 'owned-cgroup').write_text(str(group) + '\n')

    def join():
        (group / 'cgroup.procs').write_text(str(os.getpid()))

    stop, low_space = threading.Event(), threading.Event()
    minimum = dict(available)
    def watch():
        while not stop.wait(0.25):
            free = capacity()['free_bytes']
            ram = os.statvfs(browser_temp)
            free['browser_ram'] = ram.f_bavail * ram.f_frsize
            for name, value in free.items():
                minimum[name] = min(minimum[name], value)
            if free['root'] < 16 << 20 or free['tmp'] < 32 << 20 or free['browser_ram'] < 32 << 20:
                low_space.set()
                (group / 'cgroup.kill').write_text('1')
                return
    watcher = threading.Thread(target=watch, daemon=True)
    watcher.start()
    forced = False
    try:
        process = subprocess.run(['unshare', '--net', '--fork', '--kill-child=KILL',
            'python3', '-B', str(Path(__file__).resolve()), '--run', str(index), '--inside'],
            preexec_fn=join, start_new_session=True)
    finally:
        stop.set(); watcher.join(2)
        if (group / 'cgroup.procs').read_text().strip():
            forced = True
            (group / 'cgroup.kill').write_text('1')
            for _ in range(100):
                if not (group / 'cgroup.procs').read_text().strip():
                    break
                time.sleep(0.05)
        group.rmdir()
        assert browser_temp.parent == Path('/dev/shm') and browser_temp.name.startswith('meshstrata-b16logpolicy-')
        assert (browser_temp / 'owner.json').read_bytes() == (index / 'owner.json').read_bytes()
        shutil.rmtree(browser_temp)
        record_file = index / 'result.json'
        if record_file.exists():
            record = json.loads(record_file.read_text())
            record['proof']['cleanup'] = dict(owned_cgroup_removed=True,
                forced_cleanup=forced, low_space_abort=low_space.is_set(), private_browser_RAM_removed=True)
            record['proof']['minimum_available_bytes'] = minimum
            write(record_file, record); write(out / 'result.json', record)
        elif low_space.is_set():
            write(record_file, dict(result='environment_capacity_abort', product_pass=False,
                product_failure=False, own_cgroup_removed=True))
            write(ROOT / '.local/b16-log-policy-qa.json', dict(status='environment_capacity_abort',
                product_pass=False, product_failure=False, own_cgroup_removed=True,
                private_index=str(index.relative_to(ROOT))))
    return process.returncode


if __name__ == '__main__':
    raise SystemExit(main())
