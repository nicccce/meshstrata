#!/usr/bin/env python3
"""Reclaim/reconstitute only own cold reconstructible executable copies."""
import argparse,hashlib,json,os,pathlib,shutil,stat,sys
sys.dont_write_bytecode=True
from environment import ROOT,owned,case
from support import sha
def preserved(root):
 result={}
 for folder in('etc/meshstrata-controller','etc/meshstrata-node','var/lib/meshstrata-controller','var/lib/meshstrata-node','srv/recovered','srv/controller-only-recovered'):
  for p in(root/folder).rglob('*'):
   if p.is_file()and not p.is_symlink():result[str(p.relative_to(root))]=sha(p)
 return result
def main():
 a=argparse.ArgumentParser();a.add_argument('action',choices=['reclaim','restore']);a.add_argument('run',type=pathlib.Path);a.add_argument('platform',choices=['ubuntu','alpine']);args=a.parse_args();run,ram=owned(args.run);meta,root=case(run,args.platform);assert not pathlib.Path((root/'.cd-cgroup').read_text().strip()).exists(),'own source init must be stopped';h=json.loads((run/'reviewed-handoff.json').read_text());receipt=run/(args.platform+'-reconstructible-binaries.json');before=preserved(root);mapping={'opt/meshstrata-controller/meshstrata-controller':pathlib.Path(h['roles']['controller']['directory'])/'meshstrata-controller'}
 for name in('meshstrata-controller','meshstrata-agent','mihomo'):mapping['opt/meshstrata-node/'+name]=ROOT/'.local/b16rc-delivery/meshstrata-b16-local-rc1/roles/node'/name
 if args.action=='reclaim':
  assert not receipt.exists();records=[]
  for relative,source in mapping.items():
   p=root/relative;s=p.lstat();assert stat.S_ISREG(s.st_mode)and s.st_nlink==1 and not p.is_symlink()and p.resolve()==p;assert sha(p)==sha(source);assert s.st_uid==0 and stat.S_IMODE(s.st_mode)==0o755;records.append(dict(path=relative,source=str(source),sha256=sha(p),bytes=s.st_size,uid=s.st_uid,gid=s.st_gid,mode=stat.S_IMODE(s.st_mode)))
  receipt.write_text(json.dumps(dict(status='validated_before_reclaim',records=records,preserved=before),indent=2));receipt.chmod(0o600)
  for item in records:(root/item['path']).unlink()
  assert before==preserved(root);receipt.write_text(json.dumps(dict(status='cold_reconstructible_copies_reclaimed',bytes=sum(x['bytes']for x in records),records=records,preserved=before,all_state_config_identity_backup_restore_and_evidence_retained=True,restore_command='python3 -B scripts/integration/coredeploy/binary_cache.py restore '+str(run)+' '+args.platform),indent=2));print('own cold program copies reclaimed_bytes',sum(x['bytes']for x in records))
 else:
  data=json.loads(receipt.read_text());assert before==data['preserved']
  for item in data['records']:
   p=root/item['path'];source=pathlib.Path(item['source']);assert not p.exists()and sha(source)==item['sha256'];p.parent.mkdir(mode=0o755,parents=True,exist_ok=True)
   with source.open('rb')as src,p.open('xb')as dst:shutil.copyfileobj(src,dst,1<<20)
   os.chown(p,item['uid'],item['gid']);p.chmod(item['mode']);assert sha(p)==item['sha256']
  assert before==preserved(root);print('exact own cold program copies reconstituted; no product data changed')
if __name__=='__main__':main()
