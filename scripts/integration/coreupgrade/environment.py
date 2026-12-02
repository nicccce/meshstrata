"""Own retained RAM-backed roots; no source installation is writable."""
import json,os,re,subprocess,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
def owned(path):
 run=Path(path).resolve();assert run.parent==ROOT/'.local/coreupgrade';owner=json.loads((run/'owner.json').read_text());ram=Path(owner['ram_base']);assert ram.parent==Path('/tmp')and ram.name.startswith('meshstrata-coreupgrade-');assert(ram/'owner.json').read_bytes()==(run/'owner.json').read_bytes();return run,ram

def case(run,name):
 run,ram=owned(run);assert re.fullmatch('[a-z0-9_-]{1,36}',name)
 meta=json.loads((run/'cases'/(name+'.json')).read_text());root=Path(meta['root']);assert root==ram/(name+'-root');assert json.loads((root/'.meshstrata-coreupgrade').read_text())==dict(run=str(run),case=name,platform=meta['platform']);return meta,root

def target(run,name):
 meta,root=case(run,name);cg=Path((root/'.cu-cgroup').read_text().strip());assert cg.parent==Path('/sys/fs/cgroup')and cg.name.startswith('meshstrata-cu-'+Path(run).name+'-'+name+'-')
 for p in cg.rglob('cgroup.procs'):
  for word in p.read_text().split():
   pid=int(word)
   try:
    nspid=next(v.split()[1:]for v in Path(f'/proc/{pid}/status').read_text().splitlines()if v.startswith('NSpid:'))
    if len(nspid)>1 and nspid[-1]=='1'and Path(os.readlink(f'/proc/{pid}/root'))==root:
     assert pid!=1;return pid,root,meta
   except(FileNotFoundError,ProcessLookupError):pass
 raise RuntimeError('own case init not running')

def command(run,name,*argv):
 pid,_,_=target(run,name)
 return ['nsenter','--target',str(pid),'--mount','--net','--pid','--uts','--ipc','--cgroup','--root=/proc/'+str(pid)+'/root','--wd=/proc/'+str(pid)+'/root','/bin/sh','-c','test -f /.meshstrata-coreupgrade && exec "$@"','--',*map(str,argv)]

def resources(run,anticipated=0):
 run,ram=owned(run);s=os.statvfs(ram);free=s.f_bavail*s.f_frsize;assert free-anticipated>=128<<20,'private RAM workspace needs additional '+str(max(0,(128<<20)+anticipated-free))+' bytes to retain128MiB reserve'
 return dict(tmp_free=free,anticipated=anticipated,reserve=128<<20,meminfo={l.split(':')[0]:l.split(':')[1].strip()for l in Path('/proc/meminfo').read_text().splitlines()if l.startswith(('MemAvailable:','SwapFree:'))})
