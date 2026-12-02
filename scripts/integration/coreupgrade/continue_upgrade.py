#!/usr/bin/env python3
"""Continue existing v5 identities with a different independently reviewed RC."""
import argparse,contextlib,datetime,json,os,shutil,signal,socket,ssl,subprocess,sys,threading,time,traceback
from pathlib import Path
sys.dont_write_bytecode=True
from environment import ROOT,owned,target,command,resources
from checks import sha,critical_files,role_processes,assert_same_node_identity,assert_two_versions,AuthorizationBaseline
from static_v5 import Run,base,lib,assert_running_version
SOURCES={'ubuntu-v5':('ubuntu-v5-journey1','ubuntu-v5-journey5'),'alpine-old1':('alpine-v5-journey1','alpine-v5-journey1')}
def native(r,out,config,positive):
 folder=out/lib.ident('native');folder.mkdir(mode=0o700);cfg=json.loads(json.dumps(config));cfg['hosts']={'test.local':'127.0.0.1'};cfg['dns']['use-hosts']=True;cfg['tun']={'enable':False};cfg['mixed-port']=lib.port();cfg['bind-address']='127.0.0.1';cfg['dns']['listen']='127.0.0.1:%d'%lib.port();lib.write(folder/'config.json',cfg);lib.write(folder/'full-default-tun.json',config)
 for path in(folder/'config.json',folder/'full-default-tun.json'):assert subprocess.run([str(r.mihomo),'-t','-d',str(folder),'-f',str(path)],capture_output=True,timeout=20).returncode==0
 for proxy in config['proxies']:r.passwords.extend([proxy.get('password',''),proxy.get('uuid','')])
 process=lib.Owned([r.mihomo,'-d',folder,'-f',folder/'config.json'],folder/'kernel.log');r.processes.append(process)
 def request():
  if process.p.poll()is not None:raise RuntimeError('native client exited; denial cannot count')
  with socket.create_connection(('127.0.0.1',cfg['mixed-port']),timeout=3)as s:
   port=r.target.server_address[1];s.sendall(('GET http://127.0.0.1:%d/ HTTP/1.1\r\nHost: 127.0.0.1:%d\r\nConnection: close\r\n\r\n'%(port,port)).encode());body=b''
   while data:=s.recv(4096):
    body+=data
    if b'meshstrata-i03c-controlled-loopback'in body:return True
   raise AssertionError('controlled native request rejected')
 def listening():
  if process.p.poll()is not None:raise RuntimeError('native client failed before request')
  try:
   with socket.create_connection(('127.0.0.1',cfg['mixed-port']),timeout=.2):return True
  except OSError:return False
 lib.wait_for(listening,15)
 if positive:lib.wait_for(request,25)
 else:assert r.denied(request)
 return process,request

def main():
 p=argparse.ArgumentParser();p.add_argument('run',type=Path);p.add_argument('case',choices=SOURCES);p.add_argument('--phase',choices=['preflight','full','rollback'],required=True);p.add_argument('--output',required=True,type=Path);p.add_argument('--interrupt',action='store_true');p.add_argument('--recover-from',type=Path);p.add_argument('--completed-recovery',type=Path);p.add_argument('--latest-from',type=Path);a=p.parse_args();run,ram=owned(a.run);pid,root,meta=target(run,a.case);assert os.readlink('/proc/self/ns/net')==os.readlink(f'/proc/{pid}/ns/net');selection=json.loads((run/'next-selection.json').read_text());h=json.loads(Path(selection['handoff']).read_text());assert h['archive_sha256']!='eda5c588e7b8871aae519c83e99818621e31e6248ba3973d081463fa650f577f'
 out=a.output.resolve();assert out.parent==ram and not out.exists();os.umask(0o077);out.mkdir(mode=0o700);fixture,auth_source=(ram/x for x in SOURCES[a.case]);state=json.loads((fixture/'private-restart.json').read_text());saved=json.loads((auth_source/'private-authorization.json').read_text());node=state['node'];r=Run(fixture,base.OLD/'roles/controller/meshstrata-controller',base.PKG/'meshstrata-agent',base.PKG/'mihomo');events=[];commands=[];proof={};servers=[];phase='candidate_revalidation';result='fail';failure=None;latest=None;before=None;started=time.monotonic();auth=AuthorizationBaseline(r);key='/var/lib/ms-upgrade-keys/rc4-b16.key'
 def event(label,**kw):events.append(dict(step=label,seconds=round(time.monotonic()-started,3),**kw));lib.write(out/'events.json',events);print(label,flush=True)
 def service(action,check=True):
  argv=['systemctl',action,'meshstrata-node']if meta['platform']=='ubuntu'else['rc-service','meshstrata-node',action];v=subprocess.run(command(run,a.case,*argv),capture_output=True,timeout=45)
  if check:assert v.returncode==0,'normal service '+action+' failed'
  return v
 def actual(version):
  v=assert_running_version(run,a.case,'node',h['profiles'][version]['agent'],h['profiles'][version]['version'],'/opt/meshstrata-node/meshstrata-agent');want=h['profiles'][version]['node_files'];files={}
  for n in('meshstrata-agent','meshstrata-controller','mihomo'):
   files[n]=sha(root/'opt/meshstrata-node'/n);assert files[n]==want[n]
  unit='etc/systemd/system/meshstrata-node.service'if meta['platform']=='ubuntu'else'etc/init.d/meshstrata-node';name='meshstrata-node.service'if meta['platform']=='ubuntu'else'meshstrata-node.openrc';files['service_template']=sha(root/unit);assert files['service_template']==want[name]
  pkg=Path(h['profiles'][version]['root'])/'roles/node';files['manifest']=sha(root/'etc/meshstrata-node/manifest.json');assert files['manifest']==sha(pkg/'manifest.json');v['installed_roles']=files;return v
 def checkpoint(label):
  lib.wait_for(lambda:r.http.api('GET','/api/v1/nodes/'+node['id'])['control']=='online',60);lib.wait_for(lambda:r.current_observation(node['id']),75);current=critical_files(run,a.case);assert_same_node_identity(before,current)
  for path in('etc/meshstrata-node/agent.json','etc/meshstrata-node/trust/controller-ca.pem'):assert current[path]==before[path]
  route=r.http.api('GET','/api/v1/routes/'+saved['route']['id']);assert route['published']==saved['route'];lib.wait_for(auth.active['request'],30);e=auth.assert_effective()
  if latest:
   assert latest['process'].p.poll()is None;r.fetch(latest['url'],(404,))
   for _ in range(3):auth.active['request']();assert r.denied(latest['request'])
   cur=r.http.api('GET','/api/v1/subscriptions/'+latest['id']);assert cur['revoked_at']and cur['operations']and all(o['cleanup']=='confirmed'for o in cur['operations']);e['newest_post_backup_revocation_denied']=True
  event(label,authorization=e,original_identity_approved_config_and_published_route_preserved=True)
 def argv_for(action,extra=()):return [mapping.get(x,x)for x in h['commands'][action]]+list(extra)
 def record_tool(action,argv,v):
  seq=len(commands);lib.write(out/('tool-%02d.stdout'%seq),v.stdout);lib.write(out/('tool-%02d.stderr'%seq),v.stderr);entry=dict(action=action,argv=argv,exit_status=v.returncode)
  if v.returncode:
   with contextlib.suppress(ValueError):entry['error']=json.loads(v.stderr).get('error')
  commands.append(entry);lib.write(out/'commands.json',commands)
 def tool(action,extra=(),ok=True,replacements=None):
  resources(run,anticipated=85<<20);argv=argv_for(action,extra)
  if replacements:
   for flag,value in replacements.items():argv[argv.index(flag)+1]=value
  tool_started=time.monotonic();v=subprocess.run(command(run,a.case,*argv),capture_output=True,timeout=600);record_tool(action,argv,v);commands[-1]['elapsed_seconds']=round(time.monotonic()-tool_started,3);lib.write(out/'commands.json',commands);assert(v.returncode==0)==ok,'formal '+action+' refused; private tool-'+str(len(commands)-1)
  return json.loads(v.stdout)if ok else v
 def receipts(reply,label):
  rr=reply['restore_points'];assert rr
  for point in rr:
   archive=root/point['archive'].lstrip('/');assert archive.is_file()and sha(archive)==point['archive_sha256'];assert point['profile']in('old','new');views=point['restore']['node_views'];assert len(views)==1 and views[0]['node_id']==node['id']and views[0]['required_state_path']=='/var/lib/meshstrata-node';assert len(point['core_sha256'])==6
   assert not(root/views[0]['image'].lstrip('/')).exists(),'temporary empty-target validation image should be removed after receipt'
  lib.write(out/(label+'-validated-receipts.json'),rr);event(label+'_same_profile_cold_backup_empty_target_validation',profiles=[p['profile']for p in rr],archives_verified=len(rr));return rr
 def interrupt_switch(key):
  argv=argv_for('resume',['--finish','new','--backup-key-file',key,'--ack-maintenance-window']);trace=out/'real-interrupt-renames.trace';cmd=['strace','-f','-e','trace=rename,renameat,renameat2','-e','inject=rename:delay_enter=300ms','-e','inject=renameat:delay_enter=300ms','-e','inject=renameat2:delay_enter=300ms','-o',str(trace),*command(run,a.case,*argv)];old_inode=(root/'opt/meshstrata-node/meshstrata-agent').stat().st_ino
  with(out/'interrupted.stdout').open('wb')as stdout,(out/'interrupted.stderr').open('wb')as stderr:
   proc=subprocess.Popen(cmd,stdout=stdout,stderr=stderr,start_new_session=True);end=time.monotonic()+600;sent=False
   try:
    while time.monotonic()<end:
     assert proc.poll()is None,'formal switch exited before external interruption'
     jp=root/'etc/meshstrata-node/.core-upgrade/transaction.json'
     try:j=json.loads(jp.read_text())
     except(FileNotFoundError,ValueError):time.sleep(.01);continue
     if j.get('Phase')=='switching'and(root/'opt/meshstrata-node/meshstrata-agent').stat().st_ino!=old_inode:
      assert not role_processes(run,a.case,'node');assert os.getpgid(proc.pid)==proc.pid;os.killpg(proc.pid,signal.SIGKILL);proc.wait(15);sent=True;lib.write(out/'journal-at-real-sigkill.json',j);break
     time.sleep(.01)
    assert sent,'bounded partial switch interruption point not reached'
   finally:
    if proc.poll()is None:os.killpg(proc.pid,signal.SIGKILL);proc.wait(15)
  mixed=dict(agent=sha(root/'opt/meshstrata-node/meshstrata-agent'),bundled_controller=sha(root/'opt/meshstrata-node/meshstrata-controller'));assert mixed['agent']==h['profiles']['new']['node_files']['meshstrata-agent'];assert not role_processes(run,a.case,'node');event('actual_SIGKILL_during_partial_signed_switch',signal='SIGKILL',trace_scope='rename paths only; 300ms syscall scheduling delay, no IO content/error injected',managed_bytes=mixed,service_stopped=True)
 try:
  for field,path in(('archive_sha256',Path(h['archive'])),('tool_sha256',Path(h['addon_directory'])/'meshstrata-upgrade'),('entry_sha256',Path(h['addon_directory'])/'upgrade.sh'),('public_key_sha256',Path(h['public_key']))):assert sha(path)==selection['pins'][field]
  dest=root/'upgrade'/Path(h['addon_directory']).name
  if not dest.exists():shutil.copytree(h['addon_directory'],dest);dest.chmod(0o755)
  for f in Path(h['addon_directory']).iterdir():assert sha(dest/f.name)==sha(f);(dest/f.name).chmod(0o755 if f.name in('upgrade.sh','meshstrata-upgrade')else 0o644)
  inside='/upgrade/'+dest.name;mapping={str(Path(h['addon_directory'])/'upgrade.sh'):inside+'/upgrade.sh',h['public_key']:inside+'/review-key.pub',h['profiles']['old']['root']:'/packages/rc4',h['profiles']['new']['root']:'/packages/b16'}
  phase='formal_new_candidate_verify';proof['verify']=tool('verify');deps=subprocess.run(command(run,a.case,'/bin/sh','-c','command -v python3 || :; command -v openssl || :'),capture_output=True,timeout=5);proof['target_optional_dependencies']=deps.stdout.decode().splitlines();assert meta['platform']!='alpine'or not proof['target_optional_dependencies'];event('different_signed_static_candidate_verified_in_actual_platform')
  phase='restore_original_controller_and_baseline';assert json.loads((root/'etc/meshstrata-node/agent.json').read_text())['control']['node_id']==node['id'];echo=lib.TCP(('127.0.0.1',state['echo_port']),lib.Echo);r.echo='127.0.0.1:%d'%state['echo_port'];r.target=lib.http.server.ThreadingHTTPServer(('127.0.0.1',state['target_port']),lib.Target);ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.minimum_version=ssl.TLSVersion.TLSv1_3;ctx.load_cert_chain(fixture/'tls-fixture/cert.pem',fixture/'tls-fixture/key.pem');r.reality=lib.TCP(('127.0.0.1',state['reality_port']),lib.Reality);r.reality.context=ctx;r.destination='127.0.0.1:%d'%state['reality_port']
  for s in(echo,r.target,r.reality):threading.Thread(target=s.serve_forever,daemon=True).start();servers.append(s)
  r.origin=state['origin'];r.node_origin=state['node_origin'];r.ccfg=Path(state['controller_config']);r.password=state['controller_password'];r.passwords.append(r.password);r.http=lib.HTTP(r.origin,fixture/'controller-keys/web-ca.pem');r.cp=r.launch(r.controller,r.ccfg,'controller-next-'+str(time.time_ns()));lib.wait_for(lambda:r.http.api('GET','/readyz'));r.login()
  if a.recover_from:
   phase='formal_resume_old_after_bounded_wait';source=a.recover_from.resolve();assert source.parent==ram;prior_result=json.loads((source/'result.json').read_text());assert prior_result['candidate_pins']==selection['pins'];lib.write(out/'prior-journal-before-formal-recovery.json',json.loads((root/'etc/meshstrata-node/.core-upgrade/transaction.json').read_text()));proof['recovery_from']=str(source);
   if a.completed_recovery:
    completed=json.loads((a.completed_recovery/'result.json').read_text());j=json.loads((root/'etc/meshstrata-node/.core-upgrade/transaction.json').read_text());assert completed['candidate_pins']==selection['pins']and j['Phase']=='rolled_back'and j['NodeID']==node['id'];proof['resume_old']=completed['proof']['resume_old'];assert proof['resume_old']['status']=='rolled_back';proof['completed_recovery_reused']=str(a.completed_recovery);service('start')
   else:
    proof['resume_old']=tool('resume',['--finish','old','--backup-key-file',key,'--ack-maintenance-window']);assert proof['resume_old']['status']=='rolled_back'
   receipts(proof['resume_old'],'resume-old')
  else:service('start')
  proof['running_before']=actual('new'if a.phase=='rollback'else'old')
  if a.phase!='rollback':proof['running_old']=proof['running_before']
  lib.wait_for(lambda:r.current_observation(node['id']),75)
  before=critical_files(run,a.case);lib.write(out/'critical-before.json',before)
  original=next(v for k,v in json.loads((run/'v5-acceptance-result.json').read_text())['platforms'].items()if v['case']==a.case);assert(root/'etc/os-release').is_symlink()and os.readlink(root/'etc/os-release')==original['os_release_link'];assert next(l for l in(root/'etc/group').read_text().splitlines()if l.startswith('meshstrata-node:'))==original['node_account_and_group']['group']
  active=r.http.api('GET','/api/v1/subscriptions/'+saved['active']['id']);expires=datetime.datetime.fromisoformat(active['expires_at'].replace('Z','+00:00'));assert expires>datetime.datetime.now(datetime.timezone.utc)+datetime.timedelta(minutes=15),'original valid baseline nearing expiry; no silent replacement allowed'
  for kind in('active','revoked'):
   v=dict(saved[kind]);r.urls.append(v['url']);process,request=native(r,out,v['config'],kind=='active');v.update(process=process,request=request);setattr(auth,kind,v)
  auth.route=saved['route']
  if a.recover_from:
   v=json.loads((a.recover_from/'private-latest-revocation.json').read_text());proc,req=native(r,out,v['config'],False);latest=dict(v,process=proc,request=req);lib.write(out/'private-latest-revocation.json',v)
  if a.latest_from:
   v=json.loads((a.latest_from/'private-latest-revocation.json').read_text());proc,req=native(r,out,v['config'],False);latest=dict(v,process=proc,request=req);lib.write(out/'private-latest-revocation.json',v)
  checkpoint('same_v5_active_and_revoked_native_baseline_restored')
  if a.recover_from:
   proof['preflight']=prior_result['proof']['preflight'];event('pending_signed_journal_recovered_without_reinstall_or_snapshot_rewind');checkpoint('formal_resume_old_retains_newest_post_backup_revocation')
  elif a.phase=='rollback':
   journal=json.loads((root/'etc/meshstrata-node/.core-upgrade/transaction.json').read_text());assert journal['Phase']=='upgraded';event('completed_new_transaction_kept_for_direct_rollback')
  else:
   phase='formal_preflight_original_os_and_groups';prior=critical_files(run,a.case);proof['preflight']=tool('preflight',['--work-dir','/var/lib/msu-a1']);assert prior==critical_files(run,a.case);assert proof['preflight']['status']=='upgrade_preflight_ok';event('formal_preflight_exit0_original_os_release_and_group_unchanged')
  if a.phase=='preflight':result='preflight_passed';phase='preflight_complete'
  elif a.phase=='rollback':
   phase='direct_formal_rollback_with_extended_total_budget';proof['rollback']=tool('rollback',['--backup-key-file',key,'--ack-maintenance-window']);assert proof['rollback']['status']=='rolled_back';receipts(proof['rollback'],'direct-rollback');proof['running_rollback']=actual('old');checkpoint('direct_formal_rollback_exit0_latest_revocation_preserved');proof['final_journal']=json.loads((root/'etc/meshstrata-node/.core-upgrade/transaction.json').read_text());result='pass';phase='complete'
  else:
   if not a.recover_from:
    phase='incompatible_package_before_write';untouched=critical_files(run,a.case);old_processes=role_processes(run,a.case,'node');tool('verify',ok=False,replacements={'--rc4':'/packages/b16'});assert untouched==critical_files(run,a.case)and old_processes==role_processes(run,a.case,'node');assert not(root/'etc/meshstrata-node/.core-upgrade').exists();event('new_candidate_wrong_old_package_refused_before_managed_write')
    phase='formal_upgrade';key='/var/lib/ms-upgrade-keys/rc4-b16.key';assert(root/key.lstrip('/')).is_file();proof['upgrade']=tool('upgrade',['--work-dir','/var/lib/msu-a1','--backup-key-file',key,'--ack-maintenance-window']);assert proof['upgrade']['status']=='upgraded';proof['upgrade_receipts']=receipts(proof['upgrade'],'upgrade');assert proof['upgrade_receipts'][0]['profile']=='old';proof['running_new']=actual('new');assert_two_versions(proof['running_old'],proof['running_new']);checkpoint('actual_new_role_identity_authorization_and_original_published_route')
    phase='new_service_restart';time.sleep(16);service('restart');proof['running_new_after_restart']=actual('new');checkpoint('new_native_service_restart_preserves_original_baseline')
    phase='latest_post_backup_revocation';profile=r.profile('Latest revocation retained on rollback');sub,url,cfg=r.subscribe(saved['route'],profile);proc,request=native(r,out,cfg,True);request();cur=r.http.api('GET','/api/v1/subscriptions/'+sub['id']);r.http.api('DELETE','/api/v1/subscriptions/'+sub['id'],dict(expected_revision=cur['revision'],idempotency_key=lib.ident('delete')));lib.wait_for(lambda:all(o['cleanup']=='confirmed'for o in r.http.api('GET','/api/v1/subscriptions/'+sub['id'])['operations']),90);latest=dict(id=sub['id'],url=url,config=cfg,process=proc,request=request);lib.write(out/'private-latest-revocation.json',{k:v for k,v in latest.items()if k not in('process','request')});checkpoint('new_identity_positive_then_revoked_after_initial_cold_backup')
    phase='formal_latest_state_rollback';proof['rollback']=tool('rollback',['--backup-key-file',key,'--ack-maintenance-window']);assert proof['rollback']['status']=='rolled_back';proof['rollback_receipts']=receipts(proof['rollback'],'rollback');assert proof['rollback_receipts'][-1]['profile']=='old';assert proof['rollback_receipts'][-1]['core_sha256']!=proof['upgrade_receipts'][0]['core_sha256'],'rollback must validate current post-revocation checkpoint, not original snapshot';proof['running_rollback']=actual('old');checkpoint('formal_rollback_retains_newest_revocation_original_identity_and_config')
   if a.interrupt:
    phase='actual_partial_switch_interruption';time.sleep(16);interrupt_switch(key);phase='formal_resume_after_SIGKILL';proof['resume']=tool('resume',['--finish','new','--backup-key-file',key,'--ack-maintenance-window']);assert proof['resume']['status']=='upgraded';receipts(proof['resume'],'resume');proof['running_resumed']=actual('new');checkpoint('formal_resume_after_real_SIGKILL_preserves_latest_revocation')
   proof['final_journal']=json.loads((root/'etc/meshstrata-node/.core-upgrade/transaction.json').read_text());result='pass';phase='complete'
 except BaseException as exc:
  failure=dict(phase=phase,type=type(exc).__name__,message=str(exc)[:300]);lib.write(out/'private-traceback.txt',traceback.format_exc())
  if commands and commands[-1].get('error'):failure['formal_error']=commands[-1]['error']
 finally:
  try:service('stop',False);r.close();proof['own_products_stopped']=not role_processes(run,a.case,'node')
  except BaseException as exc:proof['cleanup_error_type']=type(exc).__name__;result='fail'
  for s in servers:s.shutdown();s.server_close()
  record=dict(result=result,case=a.case,platform=meta['platform'],requested_phase=a.phase,phase=phase,failure=failure,candidate_pins=selection['pins'],selected_handoff=selection['handoff'],original_v5_fixture=str(fixture),original_v5_authorization=str(auth_source/'private-authorization.json'),proof=proof,events=events,commands=commands,seconds=round(time.monotonic()-started,3),private_output=str(out),resources=resources(run));lib.write(out/'result.json',record);lib.write(run/(out.name+'-result.json'),record);print(json.dumps(dict(result=result,phase=phase,failure=failure)))
 return 0 if result in('pass','preflight_passed')else 1
if __name__=='__main__':sys.exit(main())
