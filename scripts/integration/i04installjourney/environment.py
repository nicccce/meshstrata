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
    run=run.resolve();assert run.parent==ROOT/'.local/i04installjourney'
    assert (run/'owner.json').is_file()
    return run
def target(run,name):
    run=owned(run);assert name in ('ubuntu','alpine')
    root=run/(name+'-root')
    assert (root/'.meshstrata-installjourney').read_text()==name+'\n'
    cg=Path((root/'.ij-cgroup').read_text().strip())
    assert cg.parent==Path('/sys/fs/cgroup') and cg.name.startswith('meshstrata-ij-'+run.name+'-'+name+'-')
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
    return ['nsenter','--target',str(pid),'--mount','--net','--pid','--uts','--ipc','--cgroup','--root=/proc/'+str(pid)+'/root','--wd=/proc/'+str(pid)+'/root','/bin/sh','-c','test -f /.meshstrata-installjourney && exec "$@"','--',*map(str,argv)]
def prepare(run):
    assert run.resolve().parent==ROOT/'.local/i04installjourney'
    run.mkdir(mode=0o700);os.umask(0o077)
    (run/'owner.json').write_text(json.dumps(dict(purpose='independent batch2 own namespace installation journey',host_services_allowed=False)))
    evidence={}
    for name in ('ubuntu','alpine'):
        dest=run/(name+'-root');dest.mkdir()
        if name=='ubuntu':
            archive=ROOT/'.local/i04q1b/ubuntu-prepared2.tar.gz'
            with tarfile.open(archive) as t:
                t.extractall(dest,members=(m for m in t.getmembers() if not excluded(m.name)),filter='fully_trusted')
            source=dict(archive=str(archive),sha256=hashlib.sha256(archive.read_bytes()).hexdigest())
        else:
            original=ROOT/'.local/i04q1b/alpine-root'
            assert not (original/'usr/bin/openssl').exists(),'reviewed final Alpine must not contain OpenSSL'
            def ignore(folder,names):
                rel=Path(folder).relative_to(original)
                return [n for n in names if excluded(str(rel/n))]
            shutil.copytree(original,dest,symlinks=True,ignore=ignore,dirs_exist_ok=True)
            source=dict(stopped_reviewed_root=str(original),proof=str(ROOT/'.local/i04q1b/alpine-service-proof.json'),openssl_present=False)
        for db in ('passwd','group','shadow','gshadow'):
            path=dest/'etc'/db
            if path.exists():path.write_bytes(b''.join(line for line in path.read_bytes().splitlines(keepends=True) if not line.startswith(b'meshstrata-node:')))
        for directory in ('proc','sys','dev','run','tmp','root'):(dest/directory).mkdir(exist_ok=True)
        # The outer run is 0700, but a chroot's / must be traversable by its
        # dedicated service account. A newly mkdir'd Ubuntu root inherited umask.
        dest.chmod(0o755)
        (dest/'tmp').chmod(0o1777)
        (dest/'.meshstrata-installjourney').write_text(name+'\n')
        # Drop old bookkeeping only in this clean clone; old roots stay intact.
        for path in dest.glob('.q1b*'):
            if path.is_file() or path.is_symlink():path.unlink()
        assert not (dest/'etc/meshstrata-node').exists() and not (dest/'var/lib/meshstrata-node').exists()
        evidence[name]=dict(source=source,os_release=(dest/'etc/os-release').read_text(),clean_product_paths=True)
    (run/'environment-prepared.json').write_text(json.dumps(evidence,indent=2)+'\n')
    print('clean own Ubuntu and no-OpenSSL Alpine roots prepared')
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('action',choices=['prepare','command']);p.add_argument('run',type=Path);p.add_argument('rest',nargs=argparse.REMAINDER);a=p.parse_args()
    if a.action=='prepare':prepare(a.run.resolve())
    else:raise SystemExit(subprocess.run(command(a.run.resolve(),a.rest[0],*a.rest[1:])).returncode)
