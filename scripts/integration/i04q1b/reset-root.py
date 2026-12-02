#!/usr/bin/env python3
"""Retire an OWN namespace and preserve its full failed root, then restore clean."""
import argparse
import contextlib
import os
from pathlib import Path
import signal
import tarfile
import time
from instance import target,ROOT
p=argparse.ArgumentParser();p.add_argument('name',choices=['ubuntu','alpine']);p.add_argument('tag');args=p.parse_args()
assert args.tag.isalnum()
root=ROOT/'.local/i04q1b'/(args.name+'-root')
assert (root/'.meshstrata-q1b-isolated').read_text()==args.name+'\n'
cg=Path((root/'.q1b-cgroup').read_text().strip())
assert str(cg).startswith('/sys/fs/cgroup/meshstrata-q1b-'+args.name+'-')
try:
    pid,_=target(args.name)
except RuntimeError:
    assert not any(p.read_text().strip() for p in cg.rglob('cgroup.procs')),'retired target still has processes'
else:
    os.kill(pid,signal.SIGKILL)
    for _ in range(200):
        if not Path(f'/proc/{pid}').exists():break
        time.sleep(.05)
    else:raise RuntimeError('owned init did not exit')
archive=root.parent/(args.name+'-prepared2.tar.gz') if args.name=='ubuntu' else root.parent/'alpine-rootfs.tar.gz'
# This baseline archive was made while a prior test started. Its ORIGINAL root
# is preserved. Construct a fresh test clone excluding ONLY installer resources.
def baseline_member(m):
    name=m.name.lstrip('./')
    return not any(name==p or name.startswith(p+'/') for p in ('etc/meshstrata-node','opt/meshstrata-node','var/lib/meshstrata-node','etc/systemd/system/meshstrata-node.service','etc/systemd/system/multi-user.target.wants/meshstrata-node.service','etc/init.d/meshstrata-node','etc/runlevels/default/meshstrata-node'))
saved=root.parent/(args.name+'-retired-'+args.tag);assert not saved.exists();root.rename(saved)
root.mkdir()
with tarfile.open(archive) as t:t.extractall(root,members=(m for m in t.getmembers() if baseline_member(m)),filter='fully_trusted')
for database in ('passwd','group','shadow','gshadow'):
    path=root/'etc'/database
    if path.exists():path.write_bytes(b''.join(line for line in path.read_bytes().splitlines(keepends=True) if not line.startswith(b'meshstrata-node:')))
for name in ('proc','sys','run','dev','tmp'):
    path=root/name;path.mkdir(exist_ok=True)
(root/'tmp').chmod(0o1777)
(root/'.meshstrata-q1b-isolated').write_text(args.name+'\n')
(root/'etc/resolv.conf').write_bytes(Path('/etc/resolv.conf').read_bytes())
for path in sorted(cg.rglob('*'),key=lambda p:len(p.parts),reverse=True):
    if path.is_dir():
        with contextlib.suppress(OSError):path.rmdir()
with contextlib.suppress(OSError):cg.rmdir()
print('retired owned '+args.name+' root to '+str(saved))
