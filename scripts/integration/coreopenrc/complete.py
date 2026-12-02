#!/usr/bin/env python3
"""Formal BOTH continuation, composite cold backup and empty-view recovery."""
import argparse,base64,contextlib,hashlib,importlib.util,json,os,pathlib,secrets,shlex,shutil,signal,socket,ssl,subprocess,sys,threading,time,traceback
sys.dont_write_bytecode=True
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[3]/"scripts/integration/coredeploy"))
from environment import ROOT,owned,target,command
from support import Instance as BaseInstance,sha,wait
class Instance(BaseInstance):
 def cli(self,*argv,check=True,stdin=None,timeout=60,label="command"):
  cmd=command(self.run,self.name,*map(str,argv));cmd.insert(1,"--join-cgroup");v=subprocess.run(cmd,input=stdin,capture_output=True,timeout=timeout,start_new_session=True)
  if check and v.returncode:raise AssertionError("own "+label+" refused; private diagnostics retained")
  return v
 def disk(self,reserve=128<<20,anticipated=0):
  available=os.statvfs(self.ram).f_bavail*os.statvfs(self.ram).f_frsize;assert available-anticipated>=reserve,"private RAM capacity below128MiB reserve"
  return dict(tmp_free=available,anticipated=anticipated,reserve=reserve,root_available=os.statvfs(ROOT).f_bavail*os.statvfs(ROOT).f_frsize,root_program_writes=0)
from prefix import mapped,bind,lib,module
q=module('deploy_q1a',ROOT/'scripts/integration/i04q1a/local.py')
def native_rejected(r,cfg):
 c=json.loads(json.dumps(cfg));port=lib.port();c.update(hosts={'test.local':'127.0.0.1'},tun={'enable':False},**{'mixed-port':port,'bind-address':'127.0.0.1'});c['dns']['use-hosts']=True;c['dns']['listen']='127.0.0.1:'+str(lib.port());folder=r.root/lib.ident('rejected');folder.mkdir(mode=0o700);lib.write(folder/'config.json',c);p=lib.Owned([r.mihomo,'-d',folder,'-f',folder/'config.json'],folder/'kernel.log');r.processes.append(p)
 def listening():
  with socket.create_connection(('127.0.0.1',port),timeout=1):return True
 wait(listening,15)
 def request():
  assert p.p.poll()is None
  with socket.create_connection(('127.0.0.1',port),timeout=3)as s:
   s.settimeout(3);dest=r.target.server_address[1];s.sendall(('GET http://127.0.0.1:%d/ HTTP/1.1\r\nHost: 127.0.0.1:%d\r\nConnection: close\r\n\r\n'%(dest,dest)).encode());data=b''
   while b:=s.recv(4096):
    data+=b
    if b'meshstrata-i03c-controlled-loopback'in data:return True
   raise AssertionError('native old credential rejected')
 return p,request
def processes(root,binary):
 result=[]
 for p in pathlib.Path('/proc').iterdir():
  if not p.name.isdigit():continue
  try:
   if pathlib.Path(os.readlink(p/'root'))!=root or pathlib.Path(os.readlink(p/'exe')).name!=binary:continue
   uid=int(next(x.split()[1]for x in(p/'status').read_text().splitlines()if x.startswith('Uid:')));result.append(dict(pid=int(p.name),uid=uid,start=(p/'stat').read_text().rsplit(')',1)[1].split()[19],sha256=sha(p/'exe')))
  except(OSError,ValueError):pass
 return result
def state_hashes(root):
 names=['etc/meshstrata-controller/controller.json','etc/meshstrata-controller/install-state.json','etc/meshstrata-controller/.meshstrata-controller-install','etc/meshstrata-node/agent.json','var/lib/meshstrata-controller/controller.db','var/lib/meshstrata-node/identity/management-identity.json','var/lib/meshstrata-node/setup/material.json','var/lib/meshstrata-node/runtime/checkpoint.key','var/lib/meshstrata-node/runtime/api.key','var/lib/meshstrata-node/runtime/checkpoint/checkpoint.aead','var/lib/meshstrata-node/runtime/checkpoint/initialized.aead']
 return{n:sha(root/n)for n in names if(root/n).is_file()}|{str(p.relative_to(root)):sha(p)for p in(root/'etc/meshstrata-controller/keys').glob('*')if p.is_file()}
def make_view(inst,image,out):
 view=inst.ram/(inst.name+'-recovery-view');assert not view.exists();view.mkdir(mode=0o755);view.chmod(0o755);base=ROOT/'.local/b16service/run1'/(inst.meta['platform']+'-root')
 for part in('usr','bin','sbin','lib','lib64'):
  src=base/part
  if src.is_symlink():(view/part).symlink_to(src.readlink())
  elif src.is_dir():(view/part).mkdir(mode=0o755)
 for part in('etc','var'):
  def ignore(folder,names):
   rel=pathlib.Path(folder).relative_to(base);banned=('etc/meshstrata-node','etc/meshstrata-controller','etc/systemd/system/meshstrata-node.service','etc/systemd/system/multi-user.target.wants/meshstrata-node.service','etc/init.d/meshstrata-node','etc/runlevels/default/meshstrata-node','var/lib/meshstrata-node','var/lib/meshstrata-controller','var/cache','var/log','var/lib/apt')
   return[n for n in names if any(str(rel/n)==b or str(rel/n).startswith(b+'/')for b in banned)]
  shutil.copytree(base/part,view/part,symlinks=True,ignore=ignore)
 for name in('passwd','group','shadow','gshadow'):
  if(inst.root/'etc'/name).exists():shutil.copyfile(inst.root/'etc'/name,view/'etc'/name)
 for part in('proc','sys','dev','run','tmp','opt','opt/meshstrata-node','candidate','controller-delta','srv','var/log','var/cache'):(view/part).mkdir(mode=0o755,parents=True,exist_ok=True);(view/part).chmod(0o755)
 (view/'tmp').chmod(0o1777);(view/'.meshstrata-coredeploy-view').write_text(json.dumps(dict(run=str(inst.run),source_root=str(inst.root))));mounts=[]
 def mount(src,dest,ro=False):
  inst.ns_mount('mount','--bind',src,dest);mounts.append(str(dest))
  if ro:inst.ns_mount('mount','-o','remount,bind,ro',dest)
 for part in('usr','bin','sbin','lib','lib64'):
  if(base/part).is_dir()and not(base/part).is_symlink():mount(base/part,view/part,True)
 for part in('proc','sys','dev'):mount(inst.root/part,view/part)
 mount(ROOT/'.local/b16rc-delivery/meshstrata-b16-local-rc1',view/'candidate',True);mount(ROOT/'.local/core-egress-release/controller-egress-recovery-v1',view/'controller-delta',True);mount(inst.root/'opt/meshstrata-node',view/'opt/meshstrata-node',True)
 # Plain directory bind omits the thin-root per-file read-only program submounts.
 for binary in ('meshstrata-controller','meshstrata-agent','mihomo'):mount(inst.root/'opt/meshstrata-node'/binary,view/'opt/meshstrata-node'/binary,True)
 target=view/'srv/recovered';target.mkdir(mode=0o755);mount(image,target);receipt=json.loads((image/'restore-receipt.json').read_text());assert len(receipt['node_views'])==1
 for v in receipt['node_views']:
  required=v['required_state_path'];assert required=='/var/lib/meshstrata-node';dest=view/required.lstrip('/');assert not dest.exists();dest.mkdir(mode=0o700,parents=True);mount(inst.root/v['image'].lstrip('/'),dest)
 (out/'view.json').write_text(json.dumps(dict(root=str(view),mounts=mounts,receipt=receipt),indent=2));return view,receipt
def view_command(inst,view,*argv):
 assert json.loads((view/'.meshstrata-coredeploy-view').read_text())['run']==str(inst.run);pid,_,_=target(inst.run,inst.name)
 assert view.parent==inst.ram and view.name==inst.name+'-recovery-view';magic=pathlib.Path('/proc')/str(pid)/'root/..'/view.name;assert json.loads((magic/'.meshstrata-coredeploy-view').read_text())['run']==str(inst.run)
 return['nsenter','--join-cgroup','--target',str(pid),'--mount','--net','--pid','--uts','--ipc','--cgroup','--root='+str(magic),'--wd='+str(magic),*map(str,argv)]
def main():
 a=argparse.ArgumentParser();a.add_argument('run',type=pathlib.Path);a.add_argument('platform',choices=['alpine']);a.add_argument('--case',required=True);a.add_argument('--attempt',type=int,default=1);a.add_argument('--source',required=True,type=pathlib.Path);args=a.parse_args();run,ram=owned(args.run);source=args.source.resolve();assert source.parent==ram;assert json.loads((source/'result.json').read_text())['result']=='pass_controller_only_and_both_prefix';out=ram/(args.case+'-completion'+str(args.attempt));assert not out.exists();os.umask(0o077);out.mkdir(mode=0o700);inst=Instance(run,args.case,out);h=json.loads((run/'reviewed-handoff.json').read_text());session=json.loads((source/'private-session.json').read_text());r=q.Run(out,pathlib.Path(h['roles']['controller']['directory'])/'meshstrata-controller',ROOT/'.local/b16rc-delivery/meshstrata-b16-local-rc1/roles/node/meshstrata-agent',ROOT/'.local/b16rc-delivery/meshstrata-b16-local-rc1/roles/node/mihomo');r.origin=session['origin'];r.node_origin=session['node_origin'];r.password=session['password'];r.passwords.append(r.password);r.http=lib.HTTP(r.origin,inst.root/'secure/web-ca.pem');servers=[];restored=[];events=[];proof={};phase='same_installed_Controller';result='fail';failure=None;start=time.monotonic()
 def event(step,**v):events.append(dict(step=step,at=lib.stamp(),seconds=round(time.monotonic()-start,6),**v));(out/'events.json').write_text(json.dumps(events,indent=2));print(args.platform+' '+step,flush=True)
 def login():
  for attempt in range(3):
   try:r.login();return
   except ssl.SSLError as e:
    if 'RECORD_LAYER_FAILURE' not in str(e) or attempt==2:raise
    proof.setdefault('client_TLS_transients',[]).append(dict(type=type(e).__name__,attempt=attempt+1));time.sleep(.3)
 def invoke(key,values=None,extra=(),stdin=None,ok=True,label=None):
  room=inst.disk(anticipated=(80<<20)if key in('backup','restore','recovery-keygen')else(20<<20));v=inst.cli(*mapped(h,key,values),*extra,stdin=stdin,check=False,timeout=180);n=label or key;(out/(n+'.stdout')).write_bytes(v.stdout);(out/(n+'.stderr')).write_bytes(v.stderr);assert(v.returncode==0)==ok,'official '+key+' exit '+str(v.returncode);return json.loads(v.stdout)if ok else dict(exit_code=v.returncode,source_hashes=state_hashes(inst.root),tmp=room)
 try:
  bind(inst,h);invoke('start',{'--component':'controller'},label='initial-start-controller');login();echo=lib.TCP(('127.0.0.1',session['canary']),lib.Echo);r.echo='127.0.0.1:'+str(session['canary']);r.target=lib.http.server.ThreadingHTTPServer(('127.0.0.1',0),lib.Target);servers=[echo,r.target]
  for s in servers:threading.Thread(target=s.serve_forever,daemon=True).start()
  cfg=json.loads((inst.root/'etc/meshstrata-node/agent.json').read_text());node=cfg['control']['node_id'];choices=cfg['runtime']['setup']['choices'];ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.minimum_version=ssl.TLSVersion.TLSv1_3;oldtls=ram/'alpine-journey1/tls-fixture';ctx.load_cert_chain(oldtls/'cert.pem',oldtls/'key.pem');cover_port=int(choices['reality_destination'].rsplit(':',1)[1]);r.reality=lib.TCP(('127.0.0.1',cover_port),lib.Reality);r.reality.context=ctx;threading.Thread(target=r.reality.serve_forever,daemon=True).start();servers.append(r.reality);r.destination=choices['reality_destination'];(out/'controller-keys').mkdir(mode=0o700);shutil.copyfile(inst.root/'secure/web-ca.pem',out/'controller-keys/web-ca.pem')
  phase='formal_verify_existing_combination';proof['verify']=invoke('verify');assert inst.cli('sh','-c','command -v openssl',check=False).returncode!=0;proof['no_OpenSSL']=True
  phase='current_applied_preparation_not_expired_setup_plan';proof['setup_status_before']=r.http.api('GET','/api/v1/nodes/'+node+'/setup')['state'];outbox=json.loads((inst.root/'var/lib/meshstrata-node/setup/outbox.json').read_text());proof['applied_plan_pin_matches_preserved_outbox']=outbox['plan']['plan']==outbox['report']['plan'];invoke('start',{'--component':'node'},label='initial-start-node')
  proof['services']=dict(controller=inst.service_snapshot('controller',h['roles']['controller']['sha256']),node=inst.service_snapshot('agent','18e89436d9576c73edd49615532cd08f3fc3073028d28e3ee8a2b88606981e87'));proof['node_identity']=inst.identity_hashes();proof['install_state_sha256']=sha(inst.root/'etc/meshstrata-controller/install-state.json');proof['intent_sha256']=sha(inst.root/'etc/meshstrata-controller/.meshstrata-controller-install');assert proof['services']['controller']['process']['uid']!=proof['services']['node']['process']['uid'];ready=lib.wait_for(lambda:r.current_observation(node),60)
  phase='actual_manager_independent_lifecycle';agent_before=processes(inst.root,'meshstrata-agent');invoke('stop',{'--component':'controller'},label='lifecycle-stop-controller');assert not processes(inst.root,'meshstrata-controller');assert processes(inst.root,'meshstrata-agent')==agent_before;invoke('start',{'--component':'controller'},label='lifecycle-start-controller');r.login();lib.wait_for(lambda:r.http.api('GET','/api/v1/nodes/'+node)['control']=='online',45);lib.wait_for(lambda:r.current_observation(node),60);assert processes(inst.root,'meshstrata-agent')==agent_before
  cp_before=processes(inst.root,'meshstrata-controller');invoke('stop',{'--component':'node'},label='lifecycle-stop-node');assert not processes(inst.root,'meshstrata-agent')and not processes(inst.root,'mihomo');assert processes(inst.root,'meshstrata-controller')==cp_before;r.http.api('GET','/readyz');invoke('start',{'--component':'node'},label='lifecycle-start-node');ready=lib.wait_for(lambda:r.current_observation(node),60);assert processes(inst.root,'meshstrata-controller')==cp_before;assert proof['node_identity']==inst.identity_hashes();proof['normal_manager_independent_stop_start']=True
  proof['services_after_lifecycle']=dict(controller=inst.service_snapshot('controller',h['roles']['controller']['sha256']),node=inst.service_snapshot('agent','18e89436d9576c73edd49615532cd08f3fc3073028d28e3ee8a2b88606981e87'));prep=ready;n=dict(id=node,cfg=cfg,dns=prep['dns'],sockets=prep['sockets'],endpoints=[dict(outbox['report']['endpoint_public'],host='test.local')]);event('same_signed_Alpine_both_original_identity_current_observation_true_manager_independent_stop_start_no_OpenSSL')
  phase='two_subscription_auth_baseline';route=r.route([n]);profile=r.profile('Composite exact recovery');keep,url_keep,c_keep=r.subscribe(route,profile,expiry=3600);drop,url_drop,c_drop=r.subscribe(route,profile,expiry=3600);p_keep,request_keep=r.client(c_keep);p_drop,request_drop=r.client(c_drop);request_keep();request_drop();lib.write(out/'full-keep.json',c_keep);lib.write(out/'full-drop.json',c_drop);current=r.http.api('GET','/api/v1/subscriptions/'+drop['id']);r.http.api('DELETE','/api/v1/subscriptions/'+drop['id'],dict(expected_revision=current['revision'],idempotency_key=lib.ident('delete')));lib.wait_for(lambda:all(o['cleanup']=='confirmed'for o in r.http.api('GET','/api/v1/subscriptions/'+drop['id'])['operations']),90);r.fetch(url_drop,status=(404,));assert r.denied(request_drop);request_keep();proof['active_and_confirmed_revoked_baseline']=True;lib.write(out/'private-business.json',dict(keep=keep['id'],drop=drop['id'],url_keep=url_keep,url_drop=url_drop,route=route));proof['running_native']=processes(inst.root,'mihomo');assert len(proof['running_native'])==1 and proof['running_native'][0]['sha256']==lib.LOCKED_SHA;event('new_installed_combination_real_active_and_confirmed_revoked_native_baseline')
  phase='normal_cold_service_stop';invoke('stop',{'--component':'controller'},label='stop-controller');invoke('stop',{'--component':'node'},label='stop-node');assert not any(processes(inst.root,x)for x in('meshstrata-controller','meshstrata-agent','mihomo'))
  for p in r.processes:p.stop()
  before=state_hashes(inst.root);proof['cold_source_hashes']=before
  for directory in('separate-recovery-keys','private-backups'):(inst.root/directory).mkdir(mode=0o700);(inst.root/directory).chmod(0o700)
  phase='formal_profile_keygen_and_cold_backup';invoke('recovery-keygen');proof['backup']=invoke('backup',extra=['--agent-config','/etc/meshstrata-node/agent.json']);assert before==state_hashes(inst.root);proof['archive_sha256']=sha(inst.root/'private-backups/controller.msb');event('actual_new_B18_profile_composite_cold_backup_source_bytes_unchanged')
  phase='negative_restore_profiles_before_write';initial=state_hashes(inst.root);negative='/srv/wrong-role';proof['wrong_role']=invoke('restore',{'--product-dir':'/candidate/roles/recovery','--target':negative},extra=['--ack-original-node-paths'],ok=False,label='wrong-role');assert not(inst.root/negative.lstrip('/')).exists()and initial==state_hashes(inst.root)
  argv=['/candidate/roles/recovery/meshstrata-recovery','restore','-input','/private-backups/controller.msb','-key-file','/separate-recovery-keys/profile.key','-target','/srv/wrong-version','-release-dir','/candidate/roles/node','-trust-key','/candidate/review-key.pub','-trust-key-sha256','9f76c35df648cd579e126ca5ec32bb39aeeb18c14d0c856258588b5c0e2e2678','-ack-snapshot-boundary','-ack-original-node-paths'];v=inst.cli(*argv,check=False,timeout=120);(out/'wrong-version.stderr').write_bytes(v.stderr);assert v.returncode!=0 and not(inst.root/'srv/wrong-version').exists()and initial==state_hashes(inst.root);proof['wrong_version_refused_before_target_write']=True;event('signed_wrong_role_and_original_B16_Controller_profile_refused_before_target_or_source_write')
  phase='formal_empty_target_restore';assert not(inst.root/'srv/recovered').exists();proof['restore']=invoke('restore',{'--target':'/srv/recovered'},extra=['--ack-original-node-paths']);assert initial==state_hashes(inst.root);proof['restored_image_hashes']={str(p.relative_to(inst.root/'srv/recovered')):sha(p)for p in(inst.root/'srv/recovered').rglob('*')if p.is_file()};event('new_composite_profile_empty_target_data_restored_original_source_unchanged')
  phase='empty_restore_view_original_UID_CLI';view,receipt=make_view(inst,inst.root/'srv/recovered',out);proof['restore_receipt']=receipt;source_node=inst.root/'var/lib/meshstrata-node';node_image=inst.root/'srv/recovered/agent-000/state';proof['restored_identity_hashes']={rel:sha(node_image/rel)for rel in('identity/management-identity.json','setup/material.json','runtime/checkpoint.key','runtime/api.key','runtime/checkpoint/checkpoint.aead','runtime/checkpoint/initialized.aead')};assert all(sha(source_node/rel)==v for rel,v in proof['restored_identity_hashes'].items());accounts={k:proof['services'][k]['account']for k in('controller','node')}
  def ordinary(binary,config,account,label):
   args=view_command(inst,view,'/bin/su','-s','/bin/sh','-c',shlex.join([binary,'run','-config',config]),account);p=lib.Owned(args,out/(label+'.log'),start_new_session=True);restored.append(p);return p
  ordinary('/controller-delta/meshstrata-controller','/srv/recovered/controller/config.json',accounts['controller'],'restored-controller');lib.wait_for(lambda:r.http.api('GET','/readyz'),45);r.http.api('GET','/api/v1/auth/session',status=(401,));r.login();ordinary('/opt/meshstrata-node/meshstrata-agent','/srv/recovered/agent-000/config.json',accounts['node'],'restored-agent');lib.wait_for(lambda:r.http.api('GET','/api/v1/nodes/'+node)['control']=='online',45);lib.wait_for(lambda:r.current_observation(node),60);assert r.http.api('GET','/api/v1/routes/'+route['id'])['published']==route;r.fetch(url_drop,status=(404,));raw,_,_=r.fetch(url_keep);assert json.loads(raw)['proxies']==c_keep['proxies'];p_new,request_new=r.client(json.loads(raw));p_bad,request_bad=native_rejected(r,c_drop);request_new();assert all(r.denied(request_bad)for _ in range(2));assert r.http.api('GET','/api/v1/subscriptions/'+drop['id'])['revoked_at'];proof['restore_admin_login_active_forwarding_revoked_denial']=True;proof['restored_processes']={k:processes(view,k)for k in('meshstrata-controller','meshstrata-agent','mihomo')}
  for role,expected in[('meshstrata-controller',h['roles']['controller']['sha256']),('meshstrata-agent','18e89436d9576c73edd49615532cd08f3fc3073028d28e3ee8a2b88606981e87'),('mihomo',lib.LOCKED_SHA)]:assert len(proof['restored_processes'][role])==1 and proof['restored_processes'][role][0]['sha256']==expected
  assert proof['restored_processes']['meshstrata-controller'][0]['uid']==proof['services']['controller']['process']['uid'];assert proof['restored_processes']['meshstrata-agent'][0]['uid']==proof['services']['node']['process']['uid'];event('original_UID_ordinary_restored_CLIs_exact_roles_admin_login_active_TCP_and_revoked_identity_denied');result='pass';phase='complete'
 except BaseException as exc:failure=dict(first_step=phase,type=type(exc).__name__);(out/'private-traceback.txt').write_text(traceback.format_exc());lib.write(ROOT/'.local/core-egress-openrc-observation.json',dict(status='first_breakpoint',platform=args.platform,failure=failure,private_output=str(out)))
 finally:
  if 'view'in locals():
   for role in('meshstrata-controller','meshstrata-agent'):
    for item in processes(view,role):
     with contextlib.suppress(ProcessLookupError):os.kill(item['pid'],signal.SIGTERM)
    with contextlib.suppress(Exception):wait(lambda:not processes(view,role),20)
  for p in reversed(r.processes+restored):
   with contextlib.suppress(Exception):p.stop()
  if 'view'in locals():
   with contextlib.suppress(Exception):
    stop_args=view_command(inst,view,'/bin/su','-s','/bin/sh','-c','/opt/meshstrata-node/meshstrata-agent stop-runtime -config /srv/recovered/agent-000/config.json',accounts['node']);subprocess.run(stop_args,capture_output=True,timeout=45,start_new_session=True)
  for component in('node','controller'):
   with contextlib.suppress(Exception):inst.service('agent'if component=='node'else'controller','stop')
  for s in servers:
   with contextlib.suppress(Exception):s.shutdown();s.server_close()
  proof['own_source_processes_stopped']=not any(processes(inst.root,x)for x in('meshstrata-controller','meshstrata-agent','mihomo'));proof['own_restored_processes_stopped']='view'not in locals()or not any(processes(view,x)for x in('meshstrata-controller','meshstrata-agent','mihomo'));data=dict(result=result,failure=failure,phase=phase,proof=proof,events=events,seconds=round(time.monotonic()-start,6),private_output=str(out),prefix=str(source));lib.write(out/'result.json',data);lib.write(run/(args.case+'-completion'+str(args.attempt)+'-result.json'),data);print(json.dumps(dict(result=result,failure=failure)))
 return 0 if result=='pass'else 1
if __name__=='__main__':raise SystemExit(main())
