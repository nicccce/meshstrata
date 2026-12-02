#!/usr/bin/env python3
"""Exercise the unpacked LOCAL RC ordinary entry, own newly generated data only."""
import argparse,base64,contextlib,hashlib,importlib.util,json,os,shutil,signal,socket,stat,subprocess,sys,tarfile,threading,time,traceback
from pathlib import Path
sys.dont_write_bytecode=True
ROOT=Path(__file__).resolve().parents[3];BASE=ROOT/'.local/b16rc';RC=ROOT/'.local/b16rc-delivery/meshstrata-b16-local-rc1'
spec=importlib.util.spec_from_file_location('b18_fixture',ROOT/'scripts/integration/b18/local.py');b18=importlib.util.module_from_spec(spec);spec.loader.exec_module(b18);lib=b18.lib
HANDOFF=json.loads((ROOT/'.local/b16-rc-handoff.json').read_text());PINS=dict(HANDOFF,rc_public_key_file_sha256=HANDOFF['public_key_sha256'],controller_sha256=HANDOFF['roles']['controller']['sha256']);SHA=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
POLICY=dict(log_file_bytes=16384,log_files=2,log_total_bytes=32768,log_retention_seconds=3600)
class Owned(lib.Owned):
 def __init__(self,*a,**kw):super().__init__(*a,**kw,start_new_session=True)
 def stop(self):
  if self.p.poll() is None:
   assert Path('/proc/%d/stat'%self.p.pid).read_text().split()[21]==self.start
   self.p.terminate()
   try:self.p.wait(18)
   except subprocess.TimeoutExpired:os.killpg(self.p.pid,signal.SIGKILL);self.p.wait(5);raise AssertionError('ordinary entry TERM did not stop in time')
   def no_product():
    for p in Path('/proc').iterdir():
     if not p.name.isdigit():continue
     try:
      if int((p/'stat').read_text().split()[4])!=self.p.pid:continue
      if SHA(p/'exe') in {PINS.get('controller_sha256',PINS['controller_sha256']),SHA(RC/'roles/node/meshstrata-agent')}:return False
     except (OSError,ValueError):pass
    return True
   lib.wait_for(no_product,18)
  self.file.close()
class Run(b18.Run):
 def __init__(self,root,rootfs):
  super().__init__(root,rootfs);self.controller=RC/'roles/node/meshstrata-controller';self.agent=RC/'roles/node/meshstrata-agent';self.mihomo=RC/'roles/node/mihomo';self.proofs=[]
 def entry(self,*args):return ['chroot',str(self.rootfs),'/bin/sh',str(RC/'rc.sh'),'--trust-key',str(RC/'review-key.pub'),'--trust-key-sha256',PINS['rc_public_key_file_sha256'],'--verifier-sha256',PINS['verifier_sha256'],*map(str,args)]
 def logging_check(self,paths,expect_logs=True):
  records=[]
  for path in paths:
   cfg=json.loads(path.read_text());assert all(cfg[k]==v for k,v in POLICY.items())
   folder=(self.physical(cfg['state_dir']) if expect_logs else path.parent/'state')/'logs';files=list(folder.glob('*.log')) if folder.exists() else []
   if expect_logs:assert files,'new native bounded logger produced no file'
   else:assert not folder.exists(),'operational log history unexpectedly restored'
   sizes=[p.stat().st_size for p in files];assert len(files)<=POLICY['log_files'] and sum(sizes)<=POLICY['log_total_bytes'] and all(n<=POLICY['log_file_bytes'] for n in sizes)
   for f in files:
    assert f.stat().st_mode&0o777==0o600
    for line in f.read_bytes().splitlines():json.loads(line)
   records.append(dict(files=len(files),bytes=sum(sizes),policy={k:cfg[k] for k in POLICY}))
  return records
 def command(self,binary,*args):
  if args and args[0] in ('prepare-local','setup') and '-config' in args:
   path=Path(args[args.index('-config')+1]);cfg=json.loads(path.read_text());cfg.update(POLICY);cfg['log_level']='info';lib.write(path,cfg)
  role='controller' if str(binary)==str(self.controller) else 'agent' if str(binary)==str(self.agent) else None
  return self.entry(role,*args) if role else ['chroot',str(self.rootfs),str(binary),*map(str,args)]
 def cli(self,binary,action,cfg,data=None):
  proc=subprocess.run(self.command(binary,action,'-config',cfg),input=json.dumps(data).encode() if data else b'',capture_output=True,timeout=120)
  assert proc.returncode==0,'ordinary CLI rejected: '+action+' '+proc.stderr.decode()[:160]
 def launch(self,binary,cfg,label):
  p=Owned(self.command(binary,'run','-config',cfg),self.root/(label+'.log'));self.processes.append(p);return p
 def start_nodes(self,infos=None):
  # Existing VLESS startup probes traverse downstream listeners: restore exits
  # first, observe the real node, then restore its ingress dependents.
  for i,info in enumerate(infos or self.agents):
   info['process']=self.launch(self.agent,info['path'],'agent-ordered-restart-'+str(len(self.processes))+'-'+str(i))
   lib.wait_for(lambda:self.http.api('GET','/api/v1/nodes/'+info['id'])['control']=='online',45)
   lib.wait_for(lambda:self.current_observation(info['id']),45)
 def proof(self,p,expected):
  def measured():
   for d in Path('/proc').iterdir():
    if not d.name.isdigit():continue
    try:
     if int((d/'stat').read_text().split()[4])!=p.p.pid:continue
     digest=SHA(d/'exe')
     if digest==expected:return dict(wrapper_pid=p.p.pid,product_pid=int(d.name),proc_exe_sha256=digest)
    except (OSError,ValueError):pass
   return None
  value=lib.wait_for(measured,15);self.proofs.append(value);return value
 def ui(self):
  inv=json.loads((RC/'ui/frontend-manifest.json').read_text());count=0
  for name,h in inv.items():
   if name=='.gitkeep':continue
   raw,_,_=self.http.raw('GET','/' if name=='index.html' else '/'+name)
   assert hashlib.sha256(raw).hexdigest()==h,'served asset mismatch: '+name
   count+=1
  return dict(assets=count,index_sha256=inv['index.html'],manifest_sha256=SHA(RC/'ui/frontend-manifest.json'))
 def view(self,dest,label):
  image=BASE/'targetroots'/self.root.parent.name/label;assert not image.exists();image.mkdir(parents=True,mode=0o700)
  with tarfile.open(ROOT/'.local/localrc/input'/(self.platform+'-rootfs.tar.gz')) as t:t.extractall(image,filter='fully_trusted')
  def cmd(*args):subprocess.run(list(map(str,args)),check=True,capture_output=True,timeout=25)
  for n in ('proc','sys','dev','tmp'):(image/n).mkdir(exist_ok=True)
  cmd('mount','-t','proc','proc',image/'proc');cmd('mount','--bind',image/'proc/sys',image/'proc/sys');cmd('mount','-o','remount,bind,ro',image/'proc/sys');cmd('mount','-t','sysfs','-o','ro,nosuid,nodev,noexec','sysfs',image/'sys');cmd('mount','-t','tmpfs','-o','mode=755','tmpfs',image/'dev')
  for n,m in [('null',3),('zero',5),('random',8),('urandom',9)]:os.mknod(image/'dev'/n,stat.S_IFCHR|0o666,os.makedev(1,m));(image/'dev'/n).chmod(0o666)
  (image/'dev/fd').symlink_to('/proc/self/fd');(image/'tmp').chmod(0o1777)
  for source in (BASE/'work',ROOT/'.local/b16rc-delivery'):
   target=image/str(source).lstrip('/');target.mkdir(parents=True,exist_ok=True);cmd('mount','--bind',source,target)
   if source.name=='b16rc-delivery':cmd('mount','-o','remount,bind,ro',target)
  for v in json.loads((dest/'restore-receipt.json').read_text())['node_views']:
   target=image/v['required_state_path'].lstrip('/');assert str(v['required_state_path']).startswith('/state/'+self.root.parent.name+'/') and not target.exists();target.mkdir(parents=True,mode=0o700);cmd('mount','--bind',v['image'],target)
  self.rootfs=image

def main():
 p=argparse.ArgumentParser();p.add_argument('--rootfs',type=Path,required=True);p.add_argument('--platform',choices=['ubuntu','alpine'],required=True);p.add_argument('--name',required=True);a=p.parse_args();assert a.name.isalnum() and a.rootfs.resolve()==BASE/(a.platform+'-root') and socket.gethostname()=='b16rc-'+a.platform
 root=BASE/'work'/a.name;assert not root.exists();root.mkdir(mode=0o700);source=root/'source';source.mkdir(mode=0o700)
 for d in ('keys','archives'):(root/d).mkdir(mode=0o700)
 run=Run(source,a.rootfs);checks=[];timings={};meta={};uis=[];clients=[];failure=None;result='fail';started=time.monotonic();phase='preflight'
 target=lib.http.server.ThreadingHTTPServer(('127.0.0.1',0),lib.Target);echo=lib.TCP(('127.0.0.1',0),lib.Echo);run.target=target;run.echo='127.0.0.1:%d'%echo.server_address[1]
 for server in (target,echo):threading.Thread(target=server.serve_forever,daemon=True).start()
 def check(n):checks.append(n);print(n,flush=True)
 def entry(*args,input=None,ok=True):
  t=time.monotonic();proc=subprocess.run(run.entry(*args),input=input,capture_output=True,timeout=120);assert (proc.returncode==0)==ok,'entry rejected: '+proc.stderr.decode()[:160]
  lib.write(root/('entry-%d.log'%len(list(root.glob('entry-*.log')))),proc.stderr);timings.setdefault(str(args[0]),[]).append(round(time.monotonic()-t,3));return json.loads(proc.stdout) if ok else proc
 key=root/'keys/recovery.key';archive=root/'archives/point.msb';dest=root/'restored'
 try:
  v=entry('verify');assert v['status']=='local_rc_verified';assert entry('controller','version')['commit']==HANDOFF['build_commit'];assert entry('agent','version')['commit']==HANDOFF['build_commit'];entry('installer','--verify-only',input=b'NOT CONSUMED PRIVATE INPUT');check('unpacked_ordinary_bootstrap_signatures_all_roles_original_manifests_and_installer_verify_only')
  (run.rootfs/'state'/a.name).mkdir(parents=True,mode=0o700);run.start_controller();run.proof(run.cp,PINS['controller_sha256'] if 'controller_sha256' in PINS else PINS['controller_sha256']);uis.append(run.ui());check('ordinary_prepare_initialize_login_proc_exe_and_all_served_formal_ui_assets')
  phase='nodes';run.fixture();exit_node=run.node(0,[]);ingress=run.node(1,[exit_node['id']]);nodes=run.agents.copy()
  for n in nodes:run.proof(n['process'],SHA(run.agent))
  route=run.route([ingress,exit_node]);profile=run.profile('Local RC new rule profile');keep,keepurl,keepcfg=run.subscribe(route,profile,expiry=7200);drop,dropurl,dropcfg=run.subscribe(route,profile,expiry=7200)
  for cfg in (keepcfg,dropcfg):client,request=run.client(cfg);clients.append(client);request()
  check('same_rc_two_native_node_identities_current_observation_published_route_two_real_subscriptions_tcp')
  phase='revocation';old=run.http.api('GET','/api/v1/subscriptions/'+drop['id']);run.http.api('DELETE','/api/v1/subscriptions/'+drop['id'],dict(expected_revision=old['revision'],idempotency_key=lib.ident('delete')));run.fetch(dropurl,(404,))
  lib.wait_for(lambda:all(o['cleanup']=='confirmed' for o in run.http.api('GET','/api/v1/subscriptions/'+drop['id'])['operations']),90);check('ordinary_revocation_confirmed_before_restore_point')
  phase='backup';entry('recovery','keygen','-output',key);entry('recovery','backup','-config',run.ccfg,'-key-file',key,'-output',root/'archives/live.msb','-ack-services-stopped',ok=False)
  run.stop_nodes();run.cp.stop()
  for c in clients:c.stop()
  identity=[{n:SHA(run.physical(info['cfg']['state_dir'])/n) for n in ['identity/management-identity.json','setup/material.json','runtime/checkpoint.key','runtime/checkpoint/checkpoint.aead']} for info in nodes]
  args=['-config',str(run.ccfg),'-key-file',str(key),'-output',str(archive),'-ack-services-stopped']
  for n in nodes:args+=['-agent-config',str(n['path'])]
  meta['source_logging']=run.logging_check([run.ccfg,*[n['path'] for n in nodes]]);meta['backup']=entry('recovery','backup',*args);check('combined_cold_archive_exact_original_node_manifest_plus_actual_ui_controller_role')
  # Use the independently pinned OLD RC4 ordinary entry, never rebind it.
  old=ROOT/'.local/localrc-delivery/meshstrata-local-rc4';denied=root/'old-profile-denied'
  proc=subprocess.run(['chroot',str(run.rootfs),'/bin/sh',str(old/'rc.sh'),'--trust-key',str(old/'review-key.pub'),'--trust-key-sha256','f7da1267d018ab00eb634d602c094e7b8ca5c04f3a757f53f98996422efafc5b','--verifier-sha256','9edf996149c476cdea28da9e0197d3f539eeec469d12502dcc82f3803eae83f5','recovery','restore','-input',str(archive),'-key-file',str(key),'-target',str(denied),'-ack-snapshot-boundary','-ack-original-node-paths'],capture_output=True,timeout=80)
  assert proc.returncode!=0 and b'BACKUP_VERSION_OR_RELEASE_MISMATCH' in proc.stderr and not denied.exists();check('old_rc4_entry_rejects_new_b16_backup_before_target_no_manifest_rebinding')
  meta['restore']=entry('recovery','restore','-input',archive,'-key-file',key,'-target',dest,'-ack-snapshot-boundary','-ack-original-node-paths');check('ordinary_entry_empty_target_restore_exact_role_and_snapshot_binding')
  paths=[dest/'controller/config.json',*[dest/('agent-%03d'%i)/'config.json' for i in range(2)]];meta['restored_before_start_logging']=run.logging_check(paths,False)
  phase='restored';run.view(dest,'restored');run.ccfg=dest/'controller/config.json';run.cp=run.launch(run.controller,run.ccfg,'restored-controller');lib.wait_for(lambda:run.http.api('GET','/readyz'));run.proof(run.cp,PINS['controller_sha256']);run.http.api('GET','/api/v1/auth/session',status=(401,));run.login();uis.append(run.ui())
  restored=[]
  for i,old in enumerate(nodes):
   path=dest/('agent-%03d'%i)/'config.json';cfg=json.loads(path.read_text());info=dict(old,path=path,cfg=cfg);assert identity[i]=={n:SHA(run.physical(cfg['state_dir'])/n) for n in identity[i]};restored.append(info)
  run.agents=restored;run.start_nodes()
  for n in restored:lib.wait_for(lambda:run.current_observation(n['id']),45);run.proof(n['process'],SHA(run.agent))
  assert run.http.api('GET','/api/v1/routes/'+route['id'])['published']==route
  raw,_,_=run.fetch(keepurl);client,request=run.client(json.loads(raw));clients.append(client);request();run.fetch(dropurl,(404,));denied,request=run.denied_client(dropcfg);clients.append(denied);assert run.denied(request)
  check('restored_ordinary_login_old_session_invalidated_same_node_private_identity_online_current_observation')
  check('restored_same_formal_ui_proc_exe_published_pin_kept_subscription_tcp_and_revoked_url_client_denied')
  meta['restored_running_logging']=run.logging_check([run.ccfg,*[n['path'] for n in run.agents]]);assert run.http.api('GET','/readyz')['logging']['state']=='ready';check('new_log_policy_preserved_private_bounded_streams_recreated_health_ready_after_restore')
  result='pass'
 except Exception as exc:
  failure=dict(phase=phase,type=type(exc).__name__);lib.write(root/'private-error.txt',traceback.format_exc());print(json.dumps(dict(result='fail',failure=failure)),flush=True)
 finally:
  with contextlib.suppress(Exception):run.stop_nodes()
  for p in reversed(run.processes):
   with contextlib.suppress(Exception):p.stop()
  for p in clients:
   with contextlib.suppress(Exception):p.stop()
  for server in (target,echo,getattr(run,'reality',None)):
   if server:server.shutdown();server.server_close()
  clean=all(p.p.poll() is not None for p in run.processes)
  vals=run.passwords+run.urls+[v.rsplit('/',1)[-1] for v in run.urls]+list(getattr(getattr(run,'http',None),'secrets',[]));patterns=[]
  for v in vals:
   if v:
    b=v.encode();patterns.extend((b,base64.b64encode(b),b.hex().encode()))
  for p in [key,*root.rglob('master.key'),*root.rglob('checkpoint.key'),*root.rglob('api.key')]:
   if p.exists():
    b=p.read_bytes();patterns.extend((b,base64.b64encode(b),b.hex().encode()))
  logs=list(root.rglob('*.log'));findings=[str(p.relative_to(root)) for p in logs if any(b in p.read_bytes() for b in patterns)]
  if not clean or findings:result='fail'
  record=dict(result=result,failure=failure,checks=checks,platform=a.platform,seconds=round(time.monotonic()-started,3),timings_seconds=timings,restore_points=meta,actual_executables=run.proofs,served_ui=uis,rc_index_sha256=SHA(RC/'RC.json'),artifact_archive_sha256=HANDOFF['archive_sha256'],os_release=(a.rootfs/'etc/os-release').read_text(),kernel=os.uname().release,log_scan=dict(files=len(logs),patterns=len(patterns),findings=findings),all_owned_products_stopped=clean,boundary='actual distro root / shared kernel / root CLI / controlled loopback TCP, client TUN off / no init unit installation this round')
  lib.write(root/'result.json',record);print(json.dumps(dict(result=result,checks=len(checks),evidence=str(root/'result.json'))),flush=True)
 return 0 if result=='pass' else 1
if __name__=='__main__':raise SystemExit(main())
