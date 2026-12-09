"""Small owned mount/network/process scope shared by independent recovery checks."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import time

from preflight import ROOT, capacity


def write(path, value):
    path.write_text(json.dumps(value, indent=2) + '\n')
    path.chmod(0o600)


def launch(script, index, extra):
    free = capacity()
    assert free['root'] >= 16 << 20 and free['tmp'] >= 48 << 20 and free['ram'] >= 96 << 20
    index = index.resolve()
    assert index.parent == ROOT / '.local/b16restore' and not index.exists()
    os.umask(0o077); index.mkdir(mode=0o700, parents=True)
    out = Path(tempfile.mkdtemp(prefix='meshstrata-b16restore-', dir='/tmp'))
    ram = Path(tempfile.mkdtemp(prefix='meshstrata-b16restore-', dir='/dev/shm'))
    write(index / 'owner.json', dict(purpose='independent cold recovery QA', index=str(index), out=str(out)))
    for directory in (out, ram):
        (directory / 'owner.json').write_bytes((index / 'owner.json').read_bytes())
    (index / 'private-output').write_text(str(out) + '\n')
    write(index / 'input.json', dict(out=str(out), ram=str(ram), host_net=os.readlink('/proc/self/ns/net'),
                                  host_mount=os.readlink('/proc/self/ns/mnt'), **extra))
    group = Path('/sys/fs/cgroup') / ('meshstrata-b16restore-' + str(time.monotonic_ns()))
    group.mkdir(); (group / 'memory.max').write_text(str(512 << 20))
    (index / 'owned-cgroup').write_text(str(group) + '\n')
    stop, low = threading.Event(), threading.Event()
    minimum = dict(free)
    def join(): (group / 'cgroup.procs').write_text(str(os.getpid()))
    def watch():
        while not stop.wait(.25):
            current = capacity()
            for name, value in current.items(): minimum[name] = min(minimum[name], value)
            if current['root'] < 16 << 20 or current['tmp'] < 32 << 20 or current['ram'] < 32 << 20:
                low.set(); (group / 'cgroup.kill').write_text('1'); return
    watcher = threading.Thread(target=watch, daemon=True); watcher.start(); forced = False
    try:
        result = subprocess.run(['unshare', '--mount', '--net', '--fork', '--kill-child=KILL',
            'python3', '-B', str(Path(script).resolve()), '--run', str(index), '--inside'],
            env=dict(os.environ, TMPDIR=str(ram)), preexec_fn=join)
    finally:
        stop.set(); watcher.join(2)
        if (group / 'cgroup.procs').read_text().strip():
            forced = True; (group / 'cgroup.kill').write_text('1')
            for _ in range(100):
                if not (group / 'cgroup.procs').read_text().strip(): break
                time.sleep(.05)
        peak = (group / 'memory.peak').read_text().strip()
        group.rmdir()
        repaired = False
        mapping = index / 'source-map-private.json'
        if mapping.exists():
            item = json.loads(mapping.read_text())
            original, saved = Path(item['original']), Path(item['preserved'])
            seed = Path(extra['seed_index'])
            seed_out = Path((seed / 'private-output').read_text().strip())
            assert original.is_relative_to(seed_out)
            assert saved == original.with_name(original.name + '.QA-cold-source')
            if saved.exists():
                if original.exists():
                    assert original.is_dir() and not any(original.iterdir())
                    original.rmdir()
                saved.rename(original)
                repaired = True
        assert ram.parent == Path('/dev/shm') and ram.name.startswith('meshstrata-b16restore-')
        assert (ram / 'owner.json').read_bytes() == (index / 'owner.json').read_bytes()
        shutil.rmtree(ram)
        record = index / 'result.json'
        if record.exists():
            data = json.loads(record.read_text())
            data['cleanup'] = dict(owned_cgroup_removed=True, private_RAM_removed=True,
                forced_cleanup=forced, low_space_abort=low.is_set(), memory_peak_bytes=int(peak),
                minimum_available_bytes=minimum, original_source_path_repaired_in_parent=repaired)
            write(record, data); write(out / 'result.json', data)
        elif low.is_set():
            write(record, dict(result='environment_capacity_abort', product_failure=False,
                own_cgroup_removed=True, private_RAM_removed=True, minimum_available_bytes=minimum))
    return result.returncode


def enter(index):
    data = json.loads((index / 'input.json').read_text())
    out = Path(data['out'])
    assert out.parent == Path('/tmp') and out.name.startswith('meshstrata-b16restore-')
    assert (out / 'owner.json').read_bytes() == (index / 'owner.json').read_bytes()
    assert os.readlink('/proc/self/ns/net') != data['host_net']
    assert os.readlink('/proc/self/ns/mnt') != data['host_mount']
    subprocess.run(['mount', '--make-rprivate', '/'], check=True)
    subprocess.run(['ip', 'link', 'set', 'lo', 'up'], check=True)
    return data, out
