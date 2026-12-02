#!/usr/bin/env python3
"""Own clean distro roots. Never installs services in the workspace host."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
sys.dont_write_bytecode=True
ROOT=Path(__file__).resolve().parents[3]
EXCLUDED=('proc','sys','dev','run','tmp','root','offline','trusted','secure','etc/meshstrata-node','opt/meshstrata-node','var/lib/meshstrata-node','etc/systemd/system/meshstrata-node.service','etc/systemd/system/multi-user.target.wants/meshstrata-node.service','etc/init.d/meshstrata-node','etc/runlevels/default/meshstrata-node','var/cache/apt','var/cache/apk')
def excluded(name):
    name=name.removeprefix('./').rstrip('/')
    return any(name==p or name.startswith(p+'/') for p in EXCLUDED) or name.startswith(('.q1b','.meshstrata-q1b'))
def owned(run):
    run=run.resolve();assert run.parent==ROOT/'.local/b17service'
    assert (run/'owner.json').is_file()
    return run
def target(run,name):
    run=owned(run);assert name in ('ubuntu','alpine')
    root=run/(name+'-root')
    assert (root/'.meshstrata-b17service').read_text()==name+'\n'
    cg=Path((root/'.b17s-cgroup').read_text().strip())
    assert cg.parent==Path('/sys/fs/cgroup') and cg.name.startswith('meshstrata-b17s-'+run.name+'-'+name+'-')
    for text in (p.read_text() for p in cg.rglob('cgroup.procs')):
        for word in text.split():
            pid=int(word)
            try:
                status=Path(f'/proc/{pid}/status').read_text()
                nspid=next(v.split()[1:] for v in status.splitlines() if v.startswith('NSpid:'))
                if len(nspid)>1 and nspid[-1]=='1' and Path(os.readlink(f'/proc/{pid}/root'))==root:
                    assert pid!=1;return pid,root
            except (FileNotFoundError,ProcessLookupError):pass
    raise RuntimeError('own init not running')
def command(run,name,*argv):
    pid,root=target(run,name)
    return ['nsenter','--target',str(pid),'--mount','--net','--pid','--uts','--ipc','--cgroup','--root=/proc/'+str(pid)+'/root','--wd=/proc/'+str(pid)+'/root','/bin/sh','-c','test -f /.meshstrata-b17service && exec "$@"','--',*map(str,argv)]
