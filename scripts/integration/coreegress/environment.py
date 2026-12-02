import json,os,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
def owned(run):
 run=Path(run).resolve();assert run.parent==ROOT/'.local/coreegress';d=json.loads((run/'owner.json').read_text());ram=Path(d['ram']);assert ram.parent==Path('/tmp')and ram.name.startswith('meshstrata-coreegress-');assert (ram/'owner.json').read_bytes()==(run/'owner.json').read_bytes();return run,ram

def target(run,side):
 run,ram=owned(run);assert side in('server','client');cg=Path((run/(side+'-cgroup')).read_text().strip());assert cg.parent==Path('/sys/fs/cgroup')and cg.name.startswith('meshstrata-egress-'+run.name+'-'+side+'-')
 for p in cg.rglob('cgroup.procs'):
  for value in p.read_text().split():
   pid=int(value)
   try:
    status=Path(f'/proc/{pid}/status').read_text();ids=next(x.split()[1:]for x in status.splitlines()if x.startswith('NSpid:'))
    if len(ids)>1 and ids[-1]=='1':assert str(run).encode()in Path(f'/proc/{pid}/cmdline').read_bytes();return pid,cg
   except (FileNotFoundError,ProcessLookupError):pass
 raise RuntimeError('own namespace not alive')
def command(run,side,*args):
 pid,_=target(run,side);return ['nsenter','--target',str(pid),'--mount','--net','--pid','--',*map(str,args)]
def budget(run,extra=64<<20):
 _,ram=owned(run);s=os.statvfs(ram);available=s.f_bavail*s.f_frsize;assert available-extra>=128<<20,'retain128MiB private tmpfs reserve';return dict(tmp_available=available,reserve=128<<20,anticipated=extra)
