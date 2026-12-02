#!/usr/bin/env python3
"""Clone only cold writable data; exact immutable programs bind before native init."""
import hashlib,json,os,pathlib,shutil,stat,sys
sys.dont_write_bytecode=True
ROOT=pathlib.Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'scripts/integration/coredeploy'))
from environment import owned
from support import sha
def copy(src,dst):
 s=src.lstat()
 if stat.S_ISLNK(s.st_mode):dst.symlink_to(src.readlink());os.lchown(dst,s.st_uid,s.st_gid)
 elif stat.S_ISDIR(s.st_mode):
  dst.mkdir(mode=0o700)
  for p in src.iterdir():copy(p,dst/p.name)
  shutil.copystat(src,dst,follow_symlinks=False);os.chown(dst,s.st_uid,s.st_gid)
 elif stat.S_ISREG(s.st_mode):shutil.copyfile(src,dst);shutil.copystat(src,dst);os.chown(dst,s.st_uid,s.st_gid)
def hashes(root):
 return{str(p.relative_to(root)):sha(p)for n in('etc','var','secure','opt')for p in(root/n).rglob('*')if p.is_file()and not p.is_symlink()}
def main():
 run,ram=owned(pathlib.Path(sys.argv[1]));src=ram/'alpine-root';assert not pathlib.Path((src/'.cd-cgroup').read_text().strip()).exists();name=sys.argv[2]if len(sys.argv)>2 else'alpine-openrc';assert name.startswith('alpine-openrc')and name.replace('-','').isalnum()and len(name)<=36;dest=ram/(name+'-root');assert not dest.exists();assert os.statvfs(ram).f_bavail*os.statvfs(ram).f_frsize>=192<<20;before=hashes(src);dest.mkdir(mode=0o755);dest.chmod(0o755)
 for part in('usr','bin','sbin','lib','lib64'):
  p=src/part
  if p.is_symlink():(dest/part).symlink_to(p.readlink())
  elif p.is_dir():(dest/part).mkdir(mode=0o755)
 for part in('etc','var','secure','opt'):copy(src/part,dest/part)
 for part in('proc','sys','dev','run','tmp','root','home','candidate','addon','controller-delta','trusted','packages','srv'):(dest/part).mkdir(mode=0o755,parents=True,exist_ok=True);(dest/part).chmod(0o755)
 (dest/'tmp').chmod(0o1777);meta=dict(run=str(run),case=name,platform='alpine');(dest/'.meshstrata-coredeploy').write_text(json.dumps(meta));(run/'cases'/(name+'.json')).write_text(json.dumps(dict(root=str(dest),platform='alpine')));h=json.loads((run/'reviewed-handoff.json').read_text());mapping={'opt/meshstrata-controller/meshstrata-controller':pathlib.Path(h['roles']['controller']['directory'])/'meshstrata-controller'}
 for n in('meshstrata-controller','meshstrata-agent','mihomo'):mapping['opt/meshstrata-node/'+n]=ROOT/'.local/b16rc-delivery/meshstrata-b16-local-rc1/roles/node'/n
 rows=[]
 for n,s in mapping.items():
  p=dest/n;assert not p.exists();p.touch(mode=0o755);p.chmod(0o755);rows.append(dict(target=n,source=str(s),sha256=sha(s)))
 (dest/'.readonly-programs.json').write_text(json.dumps(rows,indent=2));assert before==hashes(src);proof=dict(source=str(src),root=str(dest),case=name,source_preserved=before,clone_ownership_preserved=True,programs=rows,selected_writable_bytes=sum((src/p).stat().st_size for p in before),tmp_free_bytes=os.statvfs(ram).f_bavail*os.statvfs(ram).f_frsize,independent_native_manager=True,only_one_copy_online=True);(run/(name+'-prepare.json')).write_text(json.dumps(proof,indent=2));print(json.dumps(dict(case=name,selected_writable_bytes=proof['selected_writable_bytes'],program_copy_bytes=0,tmp_free_bytes=proof['tmp_free_bytes'])))
if __name__=='__main__':main()
