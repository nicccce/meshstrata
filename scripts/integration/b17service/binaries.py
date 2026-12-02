#!/usr/bin/env python3
"""Reclaim only exact signed executable copies from stopped OWN evidence roots."""
import argparse,json,os,stat,subprocess,sys,time
from pathlib import Path
sys.dont_write_bytecode=True
from environment import ROOT,owned
from support import sha
p=argparse.ArgumentParser();p.add_argument('action',choices=['cleanup','restore']);p.add_argument('run',type=Path);a=p.parse_args();run=owned(a.run);h=json.loads((run/'candidate-accepted.json').read_text());pkg=Path(h['fixed_product']['directory'])/'roles/node';receipt=run/'reconstructible-binaries.json'
for name in ('ubuntu','alpine'):
 root=run/(name+'-root');assert(root/'.meshstrata-b17service').read_text()==name+'\n';assert not Path((root/'.b17s-cgroup').read_text().strip()).exists()
roots={str(run/(name+'-root'))for name in ('ubuntu','alpine')}
for entry in Path('/proc').iterdir():
 if not entry.name.isdigit():continue
 try:assert os.readlink(entry/'root')not in roots,'own instance still running'
 except OSError:pass
v=subprocess.run(h['commands']['verify'],capture_output=True,timeout=90);assert v.returncode==0,'independently pinned addon/product verification refused'
mapping=[]
for name in ('ubuntu','alpine'):
 for directory,names in [('meshstrata-controller',['meshstrata-controller']),('meshstrata-node',['meshstrata-agent','meshstrata-controller','mihomo'])]:
  for binary in names:
   source=pkg/binary;target=run/(name+'-root')/'opt'/directory/binary;mapping.append((source,target,sha(source)))
def state_snapshot():
 out={}
 for name in ('ubuntu','alpine'):
  root=run/(name+'-root')
  for folder in ['etc/meshstrata-controller','etc/meshstrata-node','var/lib/meshstrata-controller','var/lib/meshstrata-node']:
   for f in(root/folder).rglob('*'):
    if f.is_file():s=f.stat();out[str(f.relative_to(run))]=dict(sha256=sha(f),mode=oct(s.st_mode&0o777),uid=s.st_uid,gid=s.st_gid)
 return out
before=state_snapshot();disk_before=os.statvfs(ROOT).f_bavail*os.statvfs(ROOT).f_frsize
if a.action=='cleanup':
 assert not receipt.exists(),'cleanup already recorded; do not overwrite'
 rows=[]
 for source,target,digest in mapping:
  s=target.lstat();assert stat.S_ISREG(s.st_mode)and s.st_nlink==1 and s.st_uid==0 and s.st_mode&0o777==0o755 and sha(target)==digest
  rows.append(dict(path=str(target.relative_to(run)),source=str(source),sha256=digest,bytes=s.st_size,mode='0755',uid=0,gid=0))
 for _,target,_ in mapping:target.unlink()
 assert before==state_snapshot(),'user state changed during binary-copy cleanup'
 data=dict(result='pass',purpose='only exact reconstructible executable copies reclaimed; all configurations/database/identity/keys/markers/results retained',files=rows,bytes_reclaimed=sum(r['bytes']for r in rows),free_before=disk_before,free_after=os.statvfs(ROOT).f_bavail*os.statvfs(ROOT).f_frsize,user_state_files_unchanged=len(before),state_sha256=__import__('hashlib').sha256(json.dumps(before,sort_keys=True).encode()).hexdigest())
 receipt.write_text(json.dumps(data,indent=2)+'\n');(run/'preserved-user-state.json').write_text(json.dumps(before,indent=2)+'\n');print('only signed executable copies reclaimed MiB',round(data['bytes_reclaimed']/2**20,1),'user state files preserved',len(before),'free MiB',round(data['free_after']/2**20,1))
else:
 data=json.loads(receipt.read_text());expected={r['path']:r for r in data['files']}
 for source,target,digest in mapping:
  row=expected[str(target.relative_to(run))];assert row['sha256']==digest
  if target.exists():assert sha(target)==digest;continue
  fd=os.open(target,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o755)
  with os.fdopen(fd,'wb')as f:f.write(source.read_bytes());f.flush();os.fsync(f.fileno())
  os.chmod(target,0o755);os.chown(target,0,0);assert sha(target)==digest
 assert before==state_snapshot()
 (run/('binaries-restored-'+str(time.time_ns())+'.json')).write_text(json.dumps(dict(result='pass',sources_verified=True,user_state_unchanged=True)))
 print('exact signed executable copies reconstructed; user data unchanged')
