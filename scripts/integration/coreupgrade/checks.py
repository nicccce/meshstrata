"""Independent byte/identity/authorization assertions; never writes a DB."""
import hashlib,json,os,stat,subprocess,time
from pathlib import Path
from environment import case,target,command,resources

def sha(path):
 with Path(path).open('rb')as f:return hashlib.file_digest(f,'sha256').hexdigest()
def critical_files(run,name):
 _,root=case(run,name);out={}
 for folder in ('etc/meshstrata-controller','etc/meshstrata-node','opt/meshstrata-controller','opt/meshstrata-node'):
  for p in(root/folder).rglob('*'):
   if p.is_file()and not p.is_symlink():s=p.stat();out[str(p.relative_to(root))]=dict(sha256=sha(p),mode=oct(s.st_mode&0o777),uid=s.st_uid,gid=s.st_gid)
 for p in(root/'var/lib').glob('meshstrata-*'):
  for rel in ('identity/management-identity.json','setup/material.json','runtime/checkpoint.key','runtime/api.key'):
   f=p/rel
   if f.is_file():out[str(f.relative_to(root))]=dict(sha256=sha(f),mode=oct(f.stat().st_mode&0o777),uid=f.stat().st_uid,gid=f.stat().st_gid)
 return out

def role_processes(run,name,role):
 _,root,_=target(run,name);wanted='meshstrata-'+('agent'if role=='node'else'controller');out=[]
 for p in Path('/proc').iterdir():
  if not p.name.isdigit():continue
  try:
   if Path(os.readlink(p/'root'))!=root:continue
   exe=os.readlink(p/'exe')
   if wanted not in Path(exe).name:continue
   status={l.split(':',1)[0]:l.split(':',1)[1].strip()for l in(p/'status').read_text().splitlines()if ':'in l};out.append(dict(pid=int(p.name),exe=exe,sha256=sha(p/'exe'),uid=int(status['Uid'].split()[0]),namespace_pid=int(status['NSpid'].split()[-1])))
  except(FileNotFoundError,ProcessLookupError):pass
 return out

def assert_running_version(run,name,role,expected_sha,expected_version,binary):
 matches=role_processes(run,name,role);assert len(matches)==1,'exactly one expected service role process required';actual=matches[0];assert actual['sha256']==expected_sha,'running executable not expected release'
 _,root,_=target(run,name);assert sha(root/binary.lstrip('/'))==expected_sha,'installed file and live image differ'
 p=subprocess.run(command(run,name,binary,'version'),capture_output=True,timeout=15);assert p.returncode==0;version=json.loads(p.stdout);assert version['version']==expected_version;return dict(actual_process=actual,version=version,installed_binary_sha256=expected_sha)

def assert_same_node_identity(before,after):
 key='var/lib/meshstrata-node/identity/management-identity.json';assert key in before and key in after and before[key]==after[key],'node identity bytes/ownership changed'
 for suffix in ('setup/material.json','runtime/checkpoint.key'):
  key='var/lib/meshstrata-node/'+suffix
  if key in before:assert before[key]==after[key],'node material/runtime key changed'

def assert_two_versions(old,new):
 assert old['version']['version']!=new['version']['version'],'not distinct released version labels'
 assert old['actual_process']['sha256']!=new['actual_process']['sha256'],'not distinct actual program bytes'

def config_identity(configuration):
 # Values are compared privately, never published in reports/logs.
 return [dict(type=p.get('type'),server=p.get('server'),port=p.get('port'),uuid=p.get('uuid'),password=p.get('password'),reality_opts=p.get('reality-opts'))for p in configuration.get('proxies',[])]

class AuthorizationBaseline:
 """Actual standard HTTPS configs + pinned native clients, through ordinary APIs."""
 def __init__(self,run):self.run=run;self.active=None;self.revoked=None
 def seed(self,node):
  r=self.run;route=r.route([node],name='Upgrade retained controlled route');profile=r.profile('Upgrade retained safe profile')
  # Revoke first, then allocate live identity. The freed endpoint may be reused;
  # either way a concurrent live positive makes a revoked negative meaningful.
  drop,url,cfg=r.subscribe(route,profile,expiry=7200);process,request=r.client(cfg);request()
  current=r.http.api('GET','/api/v1/subscriptions/'+drop['id'])
  r.http.api('DELETE','/api/v1/subscriptions/'+drop['id'],dict(expected_revision=current['revision'],idempotency_key='delete_'+os.urandom(16).hex()))
  deadline=time.monotonic()+90
  while time.monotonic()<deadline:
   value=r.http.api('GET','/api/v1/subscriptions/'+drop['id'])
   if value.get('revoked_at')and value['operations']and all(o['cleanup']=='confirmed'for o in value['operations']):break
   time.sleep(.25)
  else:raise AssertionError('revocation cleanup not confirmed')
  r.fetch(url,(404,));self.revoked=dict(id=drop['id'],url=url,config=cfg,process=process,request=request)
  keep,keepurl,keepcfg=r.subscribe(route,profile,expiry=7200);keep_process,keep_request=r.client(keepcfg);keep_request();self.active=dict(id=keep['id'],url=keepurl,config=keepcfg,process=keep_process,request=keep_request);self.route=route;self.assert_effective();return dict(route=route,live_subscription=keep['id'],revoked_subscription=drop['id'],live_positive=True,revoked_negative=True,same_endpoint=all(x.get(k)==y.get(k)for x,y in zip(keepcfg['proxies'],cfg['proxies'])for k in ('server','port')))
 def assert_effective(self):
  r=self.run;a=self.active;d=self.revoked;assert a and d
  raw,_,_=r.fetch(a['url']);now=json.loads(raw);assert config_identity(now)==config_identity(a['config']),'live delivered identity changed';r.fetch(d['url'],(404,))
  for _ in range(3):a['request']();assert r.denied(d['request']),'revoked identity forwarded'
  live=r.http.api('GET','/api/v1/subscriptions/'+a['id']);revoked=r.http.api('GET','/api/v1/subscriptions/'+d['id']);assert not live.get('revoked_at')and revoked.get('revoked_at');assert all(o['cleanup']=='confirmed'for o in revoked['operations']);return dict(live_download=200,revoked_download=404,live_native_requests=3,revoked_native_rejections=3,live_identity_unchanged=True,revoked_cleanup_confirmed=True)
