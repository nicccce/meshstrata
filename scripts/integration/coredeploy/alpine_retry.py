#!/usr/bin/env python3
"""Formal BOTH continuation, composite cold backup and empty-view recovery."""
import argparse,base64,contextlib,hashlib,importlib.util,json,os,pathlib,secrets,shlex,shutil,signal,socket,ssl,subprocess,sys,threading,time,traceback
sys.dont_write_bytecode=True
from environment import ROOT,owned,target
from support import Instance,sha,wait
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
 view=inst.ram/(inst.name+'-recovery-view');assert not view.exists();view.mkdir(mode=0o755);view.chmod(0o755);base=ROOT/'.local/b16service/run1'/(inst.name+'-root')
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
 target=view/'srv/recovered';target.mkdir(mode=0o755);mount(image,target);receipt=json.loads((image/'restore-receipt.json').read_text());assert len(receipt['node_views'])==1
 for v in receipt['node_views']:
  required=v['required_state_path'];assert required=='/var/lib/meshstrata-node';dest=view/required.lstrip('/');assert not dest.exists();dest.mkdir(mode=0o700,parents=True);mount(inst.root/v['image'].lstrip('/'),dest)
 (out/'view.json').write_text(json.dumps(dict(root=str(view),mounts=mounts,receipt=receipt),indent=2));return view,receipt
def view_command(inst,view,*argv):
 assert json.loads((view/'.meshstrata-coredeploy-view').read_text())['run']==str(inst.run);pid,_,_=target(inst.run,inst.name)
 assert view.parent==inst.ram and view.name==inst.name+'-recovery-view';magic=pathlib.Path('/proc')/str(pid)/'root/..'/view.name;assert json.loads((magic/'.meshstrata-coredeploy-view').read_text())['run']==str(inst.run)
 return['nsenter','--target',str(pid),'--mount','--net','--pid','--uts','--ipc','--cgroup','--root='+str(magic),'--wd='+str(magic),*map(str,argv)]
def main():
 a=argparse.ArgumentParser();a.add_argument('run',type=pathlib.Path);a.add_argument('platform',choices=['alpine']);a.add_argument('--source',required=True,type=pathlib.Path);args=a.parse_args();run,ram=owned(args.run);source=args.source.resolve();assert source.parent==ram;assert json.loads((source/'result.json').read_text())['result']=='pass_controller_only_and_both_prefix';out=ram/(args.platform+'-journey2');assert not out.exists();os.umask(0o077);out.mkdir(mode=0o700);inst=Instance(run,args.platform,out);h=json.loads((run/'reviewed-handoff.json').read_text());session=json.loads((source/'private-session.json').read_text());r=q.Run(out,pathlib.Path(h['roles']['controller']['directory'])/'meshstrata-controller',ROOT/'.local/b16rc-delivery/meshstrata-b16-local-rc1/roles/node/meshstrata-agent',ROOT/'.local/b16rc-delivery/meshstrata-b16-local-rc1/roles/node/mihomo');r.origin=session['origin'];r.node_origin=session['node_origin'];r.password=session['password'];r.passwords.append(r.password);r.http=lib.HTTP(r.origin,inst.root/'secure/web-ca.pem');servers=[];restored=[];events=[];proof={};phase='same_installed_Controller';result='fail';failure=None;start=time.monotonic()
 def event(step,**v):events.append(dict(step=step,at=lib.stamp(),seconds=round(time.monotonic()-start,6),**v));(out/'events.json').write_text(json.dumps(events,indent=2));print(args.platform+' '+step,flush=True)
 def invoke(key,values=None,extra=(),stdin=None,ok=True,label=None):
  room=inst.disk(anticipated=(80<<20)if key in('backup','restore','recovery-keygen')else(20<<20));v=inst.cli(*mapped(h,key,values),*extra,stdin=stdin,check=False,timeout=180);n=label or key;(out/(n+'.stdout')).write_bytes(v.stdout);(out/(n+'.stderr')).write_bytes(v.stderr);assert(v.returncode==0)==ok,'official '+key+' exit '+str(v.returncode);return json.loads(v.stdout)if ok else dict(exit_code=v.returncode,source_hashes=state_hashes(inst.root),tmp=room)
 try:
  bind(inst,h);sampler_stop=threading.Event()
  def sample():
   probe=lib.HTTP(r.origin,inst.root/'secure/web-ca.pem')
   while not sampler_stop.is_set():
    row=dict(at=lib.stamp(),controller=processes(inst.root,'meshstrata-controller'))
    try:row['https_status']=probe.raw('GET','/readyz',status=(200,503),authenticated=False)[2]
    except BaseException as e:row['https_error_type']=type(e).__name__
    try:row['openrc_status_exit']=inst.cli('rc-service','meshstrata-controller','status',check=False,timeout=4).returncode
    except BaseException as e:row['openrc_error_type']=type(e).__name__
    with(out/'service-observation.jsonl').open('a')as f:f.write(json.dumps(row)+'\n')
    sampler_stop.wait(1)
  sampler=threading.Thread(target=sample,daemon=True);sampler.start();invoke('start',{'--component':'controller'},label='same-intent-normal-start');r.login();echo=lib.TCP(('127.0.0.1',session['canary']),lib.Echo);r.echo='127.0.0.1:'+str(session['canary']);r.target=lib.http.server.ThreadingHTTPServer(('127.0.0.1',0),lib.Target);servers=[echo,r.target]
  for s in servers:threading.Thread(target=s.serve_forever,daemon=True).start()
  input_data=json.loads((inst.root/'secure/node-setup.input').read_text());plan=input_data['plan'];node=plan['node_id'];r.passwords.append(input_data['enrollment_token']);ca=(inst.root/'secure/node-control-ca.pem').read_text();created=dict(node_id=node,token=input_data['enrollment_token'],ca_pem=ca,ca_fingerprint=__import__('hashlib').sha256(ssl.PEM_cert_to_DER_cert(ca)).hexdigest());dest=[]
  def walk(v):
   if isinstance(v,dict):
    for k,x in v.items():
     if k=='reality_destination'and isinstance(x,str)and x:dest.append(x)
     walk(x)
   elif isinstance(v,list):
    for x in v:walk(x)
  walk(plan);dest=list(set(dest));assert len(dest)==1;address,number=dest[0].rsplit(':',1);context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);prior=ram/'alpine-journey1';context.load_cert_chain(prior/'tls-fixture/cert.pem',prior/'tls-fixture/key.pem');r.reality=lib.TCP((address,int(number)),lib.Reality);r.reality.context=context;threading.Thread(target=r.reality.serve_forever,daemon=True).start();servers.append(r.reality);(out/'controller-keys').mkdir(mode=0o700);shutil.copyfile(inst.root/'secure/web-ca.pem',out/'controller-keys/web-ca.pem');proof['same_original_input_sha256']=sha(inst.root/'secure/node-setup.input');proof['same_original_node_id']=node;event('same_Controller_install_intent_original_CA_plan_token_and_node_id_retried_no_reissue')
  phase='formal_both_continue';inst.disk(anticipated=130<<20);v=invoke('install_both_continue',{'--node-input':'/secure/node-setup.input','--node-ca-file':'/secure/node-control-ca.pem','--node-ca-fingerprint':created['ca_fingerprint'],'--api-endpoint':r.origin.removeprefix('https://'),'--protect-endpoint':r.node_origin.removeprefix('https://')},extra=['--approve-local-policy']);assert v['state']=='both_installed';cfg=json.loads((inst.root/'etc/meshstrata-node/agent.json').read_text());assert cfg['control']['node_id']==node;reported=r.http.api('GET','/api/v1/nodes/'+node+'/setup');assert reported['state']=='reported';r.http.api('POST','/api/v1/nodes/'+node+'/setup-apply',dict(expected_revision=plan['node_revision'],idempotency_key=lib.ident('apply'),contract='meshstrata.setup.v1',plan=reported['plan'],report=reported['report']),status=(202,));ready=lib.wait_for(lambda:r.ready(node),60);prep=ready['prepared']['preparation'];n=dict(id=node,cfg=cfg,dns=prep['dns'],sockets=prep['sockets'],endpoints=[dict(ready['prepared']['hop']['endpoint'],host='test.local')]);proof['services']=dict(controller=inst.service_snapshot('controller',h['roles']['controller']['sha256']),node=inst.service_snapshot('agent','18e89436d9576c73edd49615532cd08f3fc3073028d28e3ee8a2b88606981e87'));proof['node_identity']=inst.identity_hashes();assert proof['services']['controller']['process']['uid']!=proof['services']['node']['process']['uid'];event('actual_new_profile_both_frozen_Node_formal_report_apply_current_ready_and_UIDs_bound')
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
   args=view_command(inst,view,'/bin/su','-s','/bin/sh','-c',shlex.join([binary,'run','-config',config]),account);p=lib.Owned(args,out/(label+'.log'));restored.append(p);return p
  ordinary('/controller-delta/meshstrata-controller','/srv/recovered/controller/config.json',accounts['controller'],'restored-controller');lib.wait_for(lambda:r.http.api('GET','/readyz'),45);r.http.api('GET','/api/v1/auth/session',status=(401,));r.login();ordinary('/opt/meshstrata-node/meshstrata-agent','/srv/recovered/agent-000/config.json',accounts['node'],'restored-agent');lib.wait_for(lambda:r.http.api('GET','/api/v1/nodes/'+node)['control']=='online',45);lib.wait_for(lambda:r.current_observation(node),60);assert r.http.api('GET','/api/v1/routes/'+route['id'])['published']==route;r.fetch(url_drop,status=(404,));raw,_,_=r.fetch(url_keep);assert json.loads(raw)['proxies']==c_keep['proxies'];p_new,request_new=r.client(json.loads(raw));p_bad,request_bad=native_rejected(r,c_drop);request_new();assert all(r.denied(request_bad)for _ in range(2));assert r.http.api('GET','/api/v1/subscriptions/'+drop['id'])['revoked_at'];proof['restore_admin_login_active_forwarding_revoked_denial']=True;proof['restored_processes']={k:processes(view,k)for k in('meshstrata-controller','meshstrata-agent','mihomo')}
  for role,expected in[('meshstrata-controller',h['roles']['controller']['sha256']),('meshstrata-agent','18e89436d9576c73edd49615532cd08f3fc3073028d28e3ee8a2b88606981e87'),('mihomo',lib.LOCKED_SHA)]:assert len(proof['restored_processes'][role])==1 and proof['restored_processes'][role][0]['sha256']==expected
  assert proof['restored_processes']['meshstrata-controller'][0]['uid']==proof['services']['controller']['process']['uid'];assert proof['restored_processes']['meshstrata-agent'][0]['uid']==proof['services']['node']['process']['uid'];event('original_UID_ordinary_restored_CLIs_exact_roles_admin_login_active_TCP_and_revoked_identity_denied');result='pass';phase='complete'
 except BaseException as exc:failure=dict(first_step=phase,type=type(exc).__name__);(out/'private-traceback.txt').write_text(traceback.format_exc());lib.write(ROOT/'.local/core-egress-deploy-observation.json',dict(status='first_breakpoint',platform=args.platform,failure=failure,private_output=str(out)))
 finally:
  if 'sampler_stop'in locals():sampler_stop.set();sampler.join(8)
  if 'view'in locals():
   for role in('meshstrata-controller','meshstrata-agent'):
    for item in processes(view,role):
     with contextlib.suppress(ProcessLookupError):os.kill(item['pid'],signal.SIGTERM)
    with contextlib.suppress(Exception):wait(lambda:not processes(view,role),20)
  for p in reversed(r.processes+restored):
   with contextlib.suppress(Exception):p.stop()
  if 'view'in locals():
   with contextlib.suppress(Exception):
    args=view_command(inst,view,'/bin/su','-s','/bin/sh','-c','/opt/meshstrata-node/meshstrata-agent stop-runtime -config /srv/recovered/agent-000/config.json',accounts['node']);subprocess.run(args,capture_output=True,timeout=45)
  for component in('node','controller'):
   with contextlib.suppress(Exception):inst.service('agent'if component=='node'else'controller','stop')
  for s in servers:
   with contextlib.suppress(Exception):s.shutdown();s.server_close()
  proof['own_source_processes_stopped']=not any(processes(inst.root,x)for x in('meshstrata-controller','meshstrata-agent','mihomo'));proof['own_restored_processes_stopped']='view'not in locals()or not any(processes(view,x)for x in('meshstrata-controller','meshstrata-agent','mihomo'));data=dict(result=result,failure=failure,phase=phase,proof=proof,events=events,seconds=round(time.monotonic()-start,6),private_output=str(out),prefix=str(source));lib.write(out/'result.json',data);lib.write(run/(args.platform+'-journey1-result.json'),data);print(json.dumps(dict(result=result,failure=failure)))
 return 0 if result=='pass'else 1
if __name__=='__main__':raise SystemExit(main())
