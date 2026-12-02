#!/usr/bin/env python3
"""Controlled cold Node-only restore for producer preflight, never original writes."""
import hashlib,json,os,shutil,stat,sys,tempfile,time,uuid
from pathlib import Path
sys.dont_write_bytecode=True
from environment import ROOT
h=json.loads((ROOT/'.local/core-upgrade-handoff.json').read_text());assert Path(h['addon_directory']).name.startswith('node-rc4-b16-static-v6')
run=ROOT/'.local/coreupgrade/producer-preflight-v6-r3';assert not run.exists();run.mkdir(mode=0o700)
ram=Path(tempfile.mkdtemp(prefix='meshstrata-coreupgrade-producer-v6-',dir='/tmp'));ram.chmod(0o755)
owner=dict(purpose='producer controlled original RC4 Node restore: read-only preflight compatibility only',ram_base=str(ram),host_services_allowed=False,created_at=time.time())
for p in (run/'owner.json',ram/'owner.json'):p.write_text(json.dumps(owner))
(run/'ram-base').write_text(str(ram)+'\n');(run/'cases').mkdir(mode=0o700)
def sha(p):
 with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def regulars(path):
 return {str(p.relative_to(path)):dict(sha256=sha(p),uid=p.stat().st_uid,gid=p.stat().st_gid,mode=oct(p.stat().st_mode&0o777)) for p in path.rglob('*') if p.is_file() and not p.is_symlink()}
def copytree(source,target):
 def skip(folder,names):
  ignored=[]
  for name in names:
   p=Path(folder)/name
   if stat.S_ISSOCK(p.lstat().st_mode):
    assert name in ('health.sock','m.sock'),'unexpected cold special file';ignored.append(name)
  return ignored
 shutil.copytree(source,target,symlinks=True,ignore=skip)
 for p in [source,*source.rglob('*')]:
  q=target/p.relative_to(source);s=p.lstat()
  if stat.S_ISSOCK(s.st_mode):continue
  os.chown(q,s.st_uid,s.st_gid,follow_symlinks=False)
for platform,case in [('ubuntu','ubuntu-old2'),('alpine','alpine-old1')]:
 if platform=='alpine':
  source=ROOT/'.local/i04installjourney/run1/alpine-root';cg=Path((source/'.ij-cgroup').read_text().strip())
 else:
  meta=json.loads((ROOT/'.local/coreupgrade/run1/cases'/(case+'.json')).read_text());source=Path(meta['root']);cg=Path((source/'.cu-cgroup').read_text().strip())
 assert not cg.exists(),'original must remain stopped'
 free=shutil.disk_usage('/tmp').free;assert free>=240<<20,'retain 128MiB+96MiB runtime reserve'
 base=ROOT/'.local/b16service/run1'/(platform+'-root');name=platform+'-v6';root=ram/(name+'-root');root.mkdir(mode=0o755)
 for part in ('usr','bin','sbin','lib','lib64'):
  p=base/part
  if p.is_symlink():(root/part).symlink_to(p.readlink())
  elif p.is_dir():(root/part).mkdir(mode=0o755)
 for n in ['etc','proc','sys','dev','run','tmp','root','opt/meshstrata-node','work','packages/rc4','packages/b16','upgrade/candidate','var/lib','var/log','var/cache','var/tmp']:(root/n).mkdir(mode=0o755,parents=True,exist_ok=True)
 for n in ['tmp','var/tmp']:(root/n).chmod(0o1777)
 (root/'root').chmod(0o700)
 # Actual original public identity records, including Alpine self-membership.
 for n in ['passwd','group','nsswitch.conf','os-release']:
  p=source/'etc'/n
  if p.exists() or p.is_symlink():shutil.copy2(p,root/'etc'/n,follow_symlinks=False)
 if platform=='ubuntu':
  d=root/'etc/systemd/system';d.mkdir(parents=True);(d/'q1b-test.target').write_text('[Unit]\nDescription=Producer isolated preflight target\nDefaultDependencies=no\nAllowIsolate=yes\n')
  shutil.copy2(source/'etc/systemd/system/meshstrata-node.service',d/'meshstrata-node.service')
 else:
  shutil.copy2(base/'etc/inittab',root/'etc/inittab');shutil.copy2(base/'etc/rc.conf',root/'etc/rc.conf')
  d=root/'etc/init.d';d.mkdir();
  for p in (base/'etc/init.d').iterdir():
   if 'meshstrata' not in p.name:shutil.copy2(p,d/p.name,follow_symlinks=False)
  shutil.copy2(source/'etc/init.d/meshstrata-node',d/'meshstrata-node')
  for n in ['boot','default','sysinit','shutdown']:(root/'etc/runlevels'/n).mkdir(parents=True)
 (root/'etc/machine-id').write_text(uuid.uuid4().hex+'\n')
 # No Controller config/password, old test environment, private system key, or
 # unrelated service state is copied. These Node materials are the chosen test.
 before={'etc':regulars(source/'etc/meshstrata-node'),'state':regulars(source/'var/lib/meshstrata-node')}
 for n in ['etc/meshstrata-node','var/lib/meshstrata-node']:copytree(source/n,root/n)
 marker=os.getxattr(source/'var/lib/meshstrata-node','user.meshstrata.node-install');os.setxattr(root/'var/lib/meshstrata-node','user.meshstrata.node-install',marker)
 shutil.copy2(source/'opt/meshstrata-node/.meshstrata-installer',root/'opt/meshstrata-node/.meshstrata-installer')
 for n in ['meshstrata-agent','meshstrata-controller','mihomo']:
  assert sha(source/'opt/meshstrata-node'/n)==sha(ROOT/'.local/localrc-delivery/meshstrata-local-rc4/roles/node'/n);(root/'opt/meshstrata-node'/n).touch(mode=0o755)
 assert regulars(root/'etc/meshstrata-node')==before['etc'] and regulars(root/'var/lib/meshstrata-node')==before['state']
 (root/'.producer-addon-path').write_text(h['addon_directory']+'\n');(root/'.meshstrata-coreupgrade').write_text(json.dumps(dict(run=str(run),case=name,platform=platform)))
 m=dict(root=str(root),platform=platform,source=str(source),model='controlled cold restore of genuine original signed RC4 Node installation; original unmodified',source_cgroup=str(cg),original_records=before,source_marker_sha256=hashlib.sha256(marker).hexdigest(),account_and_os_identity_unmodified=True,candidate_archive_sha256=h['archive_sha256'])
 (run/'cases'/(name+'.json')).write_text(json.dumps(m,indent=2)+'\n')
 assert not cg.exists() and regulars(source/'etc/meshstrata-node')==before['etc'] and regulars(source/'var/lib/meshstrata-node')==before['state']
print('producer controlled cold clones ready; original stopped installations unchanged; no old binary/data duplication beyond required Node private state')
