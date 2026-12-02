"""Locate and enter only the two owned namespace roots; never target host init."""
import os
from pathlib import Path
import subprocess
ROOT=Path(__file__).resolve().parents[3]
def target(name):
    assert name in ('ubuntu','alpine')
    root=ROOT/'.local/i04q1b'/(name+'-root')
    assert (root/'.meshstrata-q1b-isolated').read_text()==name+'\n'
    cg=Path((root/'.q1b-cgroup').read_text().strip())
    assert str(cg).startswith('/sys/fs/cgroup/meshstrata-q1b-'+name+'-')
    for value in ' '.join(p.read_text() for p in cg.rglob('cgroup.procs')).split():
        pid=int(value)
        status=Path(f'/proc/{pid}/status').read_text()
        nspid=next(line.split()[1:] for line in status.splitlines() if line.startswith('NSpid:'))
        if len(nspid)>1 and nspid[-1]=='1':
            assert Path(os.readlink(f'/proc/{pid}/root'))==root
            assert pid!=1
            return pid,root
    raise RuntimeError('owned init is not running')
def command(name,*args):
    pid,root=target(name)
    return ['nsenter','--target',str(pid),'--mount','--net','--pid','--uts','--ipc','--cgroup','--root=/proc/'+str(pid)+'/root','--wd=/proc/'+str(pid)+'/root','/bin/sh','-c','test -f /.meshstrata-q1b-isolated && exec "$@"','--',*map(str,args)]
if __name__=='__main__':
    import sys
    raise SystemExit(subprocess.run(command(sys.argv[1],*sys.argv[2:])).returncode)
