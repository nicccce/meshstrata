#!/usr/bin/env python3
"""Static v5 independent real service journey. Only own roots + ordinary APIs."""
import argparse,contextlib,importlib.util,json,os,re,shutil,socket,ssl,subprocess,sys,threading,time,traceback
from pathlib import Path
sys.dont_write_bytecode=True
from environment import ROOT,owned,target,command,resources
from checks import sha,critical_files,role_processes,assert_running_version as raw_running_version,assert_same_node_identity,assert_two_versions,AuthorizationBaseline
spec=importlib.util.spec_from_file_location('v5_baseline',Path(__file__).with_name('baseline.py'));base=importlib.util.module_from_spec(spec);spec.loader.exec_module(base);q1a=base.q1a;lib=base.lib
def assert_running_version(*args):
 return lib.wait_for(lambda:raw_running_version(*args),45)
PINS=dict(archive_sha256='eda5c588e7b8871aae519c83e99818621e31e6248ba3973d081463fa650f577f',manifest_sha256='0b783cf358d27d5b6815f955a73a5b0f73c297c852b10f10ca72764f74d406ed',signed_sums_sha256='874c6e8c4ff1a9c9bd8ae54256f5266c06e256ba3f93d57346a810b30a652c28',public_key_sha256='f04ebb5b4490c92d3710ce3664c25911cfdb26dfd63593fd74298f6522d3d713',tool_sha256='f7cfb09e94ae7b3f6c27eb5a1a1a6b62e86fe9f6decc46e44fc802077d8b2ac1',entry_sha256='06d6a66fc712de5e2a3d394e2490300d22d359ca0c5b7dde144309bdc5998050')
def review(run,out,handoff_path=None):
 hpath=handoff_path or ROOT/'.local/core-upgrade-handoff.json';h=json.loads(hpath.read_text());assert h['status']=='static_v5_ready_for_real_service_upgrade_and_rollback_acceptance';assert all(h[k]==v for k,v in PINS.items())
 d=Path(h['addon_directory']);assert d==ROOT/'.local/core-upgrade-release/node-rc4-b16-static-v5'
 for field,path in [('archive_sha256',Path(h['archive'])),('manifest_sha256',d/'manifest.json'),('signed_sums_sha256',d/'SHA256SUMS'),('public_key_sha256',d/'review-key.pub'),('tool_sha256',d/'meshstrata-upgrade'),('entry_sha256',d/'upgrade.sh')]:assert sha(path)==PINS[field],field
 p=subprocess.run(['openssl','pkeyutl','-verify','-pubin','-inkey',str(d/'review-key.pub'),'-rawin','-in',str(d/'SHA256SUMS'),'-sigfile',str(d/'SHA256SUMS.sig')],capture_output=True,timeout=10);assert p.returncode==0
 names=[]
 for line in(d/'SHA256SUMS').read_text().splitlines():
  digest,name=line.split('  ');assert Path(name).name==name and name not in names and sha(d/name)==digest;names.append(name)
 lib.write(out/'reviewed-handoff.json',h);return h,dict(pins=PINS,signed_files=names,trust_source='explicit coordinator archive SHA plus independently pinned producer handoff key/tool/entry; existing RC4/B16 trust unchanged')

class Run(q1a.Run):
 def client(self,*args,**kwargs):
  process,request=super().client(*args,**kwargs)
  def live_request():
   if process.p.poll() is not None:raise RuntimeError('own native client exited; cannot count credential rejection')
   return request()
  return process,live_request
 def route(self,nodes,*args,**kwargs):
  public=json.loads(json.dumps(nodes))
  for node in public:
   for endpoint in node['endpoints']:endpoint['host']='test.local'
  return super().route(public,*args,**kwargs)
 def subscribe(self,route,profile,expiry=7200):
  # Optional initial_selections is omitted: the single-route default is reviewed
  # through the standard server-generated groups, as for the ordinary UI.
  prefs=dict(mode='tun',ipv6=False,business_udp=False,all_routes_group=True,group_by_exit=True,selections=[],dns=dict(bootstrap=['192.0.2.53'],proxy_servers=['192.0.2.53'],business=['https://192.0.2.53/dns-query']))
  body=dict(expected_revision=0,idempotency_key=lib.ident('create'),name='Upgrade controlled subscription',expires_at=lib.stamp(expiry),profile=profile,routes=[route],preferences=prefs)
  lib.write(self.root/('subscription-input-'+body['idempotency_key']+'.json'),body)
  raw,_,status=self.http.raw('POST','/api/v1/subscriptions',body,status=(200,202,400,409,422));lib.write(self.root/('subscription-response-'+body['idempotency_key']+'.json'),raw);reply=json.loads(raw);assert status in(200,202),'subscription rejected: '+json.dumps(reply);v=reply;v=lib.wait_for(lambda:self.confirmed(v['id']),90);url=self.copy(v['id']);raw,headers,_=self.fetch(url);assert headers['Cache-Control']=='no-store';cfg=json.loads(raw);assert cfg['tun']['enable']and len(cfg['proxies'])==1
  self.passwords.extend(p.get('password',p.get('uuid',''))for p in cfg['proxies']);return v,url,cfg

def main():
 p=argparse.ArgumentParser();p.add_argument('run',type=Path);p.add_argument('case');p.add_argument('--output',type=Path,required=True);p.add_argument('--failure',choices=['after-agent','after-start'],required=True);p.add_argument('--resume-from',type=Path);a=p.parse_args();run,ram=owned(a.run);pid,root,meta=target(run,a.case)
 assert os.readlink('/proc/self/ns/net')==os.readlink(f'/proc/{pid}/ns/net');out=a.output.resolve();assert out.parent==ram and not out.exists();os.umask(0o077);out.mkdir(mode=0o700)
 r=Run((a.resume_from.resolve() if a.resume_from else out),base.OLD/'roles/controller/meshstrata-controller',base.PKG/'meshstrata-agent',base.PKG/'mihomo');started=time.monotonic();phase='independent_signature_review';result='fail';failure=None;proof={};events=[];servers=[];commands=[];node=None;auth=None
 def event(label,**data):
  events.append(dict(step=label,elapsed=round(time.monotonic()-started,3),**data));lib.write(out/'events.json',events);print(label,flush=True)
 def service(action,check=True):
  argv=['systemctl',action,'meshstrata-node']if meta['platform']=='ubuntu'else['rc-service','meshstrata-node',action];v=subprocess.run(command(run,a.case,*argv),capture_output=True,timeout=45)
  if check:assert v.returncode==0,'own init operation failed: '+action
  return v
 def save_restart():
  lib.write(out/'private-restart.json',dict(controller_config=str(r.ccfg),controller_password=r.password,origin=r.origin,node_origin=r.node_origin,echo_port=echo.server_address[1],target_port=r.target.server_address[1],reality_port=r.reality.server_address[1],node=node))
 def checkpoint(label):
  ready=lib.wait_for(lambda:r.current_observation(node['id']),75);assert ready['observation']['current']
  current=critical_files(run,a.case);assert_same_node_identity(before,current);assert current['etc/meshstrata-node/agent.json']==before['etc/meshstrata-node/agent.json'];e=auth.assert_effective()
  if latest:
   r.fetch(latest['url'],(404,))
   for _ in range(3):auth.active['request']();assert r.denied(latest['request'])
   cur=r.http.api('GET','/api/v1/subscriptions/'+latest['id']);assert cur['revoked_at']and all(o['cleanup']=='confirmed'for o in cur['operations']);e['post_snapshot_revoked_denied']=True
  event(label,authorization=e,identity_and_approved_config_unchanged=True);return current
 def tool(action,extra=(),ok=True,replacements=None):
  resources(run,anticipated=85<<20);argv=[mapping.get(s,s)for s in handoff['commands'][action]]+list(extra)
  if replacements:
   for flag,value in replacements.items():argv[argv.index(flag)+1]=value
  seq=len(commands);v=subprocess.run(command(run,a.case,*argv),capture_output=True,timeout=200);lib.write(out/('tool-%02d.stdout'%seq),v.stdout);lib.write(out/('tool-%02d.stderr'%seq),v.stderr)
  entry=dict(action=action,argv=argv,exit_status=v.returncode,stdout_sha256=sha(out/('tool-%02d.stdout'%seq)),stderr_sha256=sha(out/('tool-%02d.stderr'%seq)));commands.append(entry);lib.write(out/'tool-commands.json',commands)
  assert (v.returncode==0)==ok,'formal '+action+' returned unexpected exit; private evidence tool-'+str(seq)
  if ok:return json.loads(v.stdout)
  try:error=json.loads(v.stderr)
  except ValueError:error={}
  entry['error_code']=error.get('error','non-json-refusal');return v
 def negative(label,action='preflight',extra=(),replacements=None):
  old=critical_files(run,a.case);procs=role_processes(run,a.case,'node');v=tool(action,extra,False,replacements);assert old==critical_files(run,a.case);assert procs==role_processes(run,a.case,'node');assert not(root/'etc/meshstrata-node/.core-upgrade').exists();event(label,exit_status=v.returncode,managed_inputs_unchanged=True)
 latest=None;before=None
 try:
  handoff,proof['independent_review']=review(run,out);proof['original_release_verification']=base.verify_releases();resources(run,anticipated=220<<20)
  dest=root/'upgrade/static-v5'
  if not dest.exists():shutil.copytree(handoff['addon_directory'],dest);dest.chmod(0o755)
  else:
   for f in Path(handoff['addon_directory']).iterdir():assert sha(dest/f.name)==sha(f)
  for f in dest.iterdir():f.chmod(0o755 if f.name in ('upgrade.sh','meshstrata-upgrade')else 0o644)
  mapping={str(Path(handoff['addon_directory'])/'upgrade.sh'):'/upgrade/static-v5/upgrade.sh',handoff['public_key']:'/upgrade/static-v5/review-key.pub',str(base.OLD):'/packages/rc4',str(base.NEW):'/packages/b16'}
  phase='formal_static_verify'
  if a.resume_from:proof['platform_verify']=json.loads((a.resume_from/'result.json').read_text())['proof']['platform_verify'];event('same_static_entry_verification_reused_from_original_case')
  else:proof['platform_verify']=tool('verify');event('formal_static_entry_full_original_signatures_verified')
  deps=subprocess.run(command(run,a.case,'/bin/sh','-c','command -v python3 || :; command -v openssl || :'),capture_output=True,timeout=5);proof['target_optional_dependency_paths']=deps.stdout.decode().splitlines();assert meta['platform']!='alpine'or not proof['target_optional_dependency_paths']
  if a.resume_from:
   phase='normal_same_fixture_recovery';source=a.resume_from.resolve();assert source.parent==ram;state=json.loads((source/'private-restart.json').read_text());node=state['node'];assert node and json.loads((root/'etc/meshstrata-node/agent.json').read_text())['control']['node_id']==node['id']
   echo=lib.TCP(('127.0.0.1',state['echo_port']),lib.Echo);r.echo='127.0.0.1:%d'%state['echo_port'];r.target=lib.http.server.ThreadingHTTPServer(('127.0.0.1',state['target_port']),lib.Target)
   ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.minimum_version=ssl.TLSVersion.TLSv1_3;ctx.load_cert_chain(source/'tls-fixture/cert.pem',source/'tls-fixture/key.pem');r.reality=lib.TCP(('127.0.0.1',state['reality_port']),lib.Reality);r.reality.context=ctx;r.destination='127.0.0.1:%d'%state['reality_port']
   for server in(echo,r.target,r.reality):threading.Thread(target=server.serve_forever,daemon=True).start();servers.append(server)
   r.origin=state['origin'];r.node_origin=state['node_origin'];r.ccfg=Path(state['controller_config']);r.password=state['controller_password'];r.passwords.append(r.password);r.http=lib.HTTP(r.origin,source/'controller-keys/web-ca.pem');r.cp=r.launch(r.controller,r.ccfg,'controller-resume-'+str(time.time_ns()));lib.wait_for(lambda:r.http.api('GET','/readyz'));r.login();service('start');lib.wait_for(lambda:r.current_observation(node['id']),60);save_restart()
   proof['running_old']=assert_running_version(run,a.case,'node',handoff['profiles']['old']['agent'],'i04-q1b-offline','/opt/meshstrata-node/meshstrata-agent');event('same_original_controller_ca_node_restored_via_normal_service_start')
  else:
   phase='pre_write_negative_inputs';negative('wrong_new_package_as_old_refused_before_write','verify',replacements={'--rc4':'/packages/b16'});negative('unsupported_role_refused_before_write','preflight',extra=['--role','controller']);negative('unknown_uninstalled_target_refused_before_write','preflight',extra=['--work-dir','/var/lib/msu-a1'])
   assert not(root/'etc/meshstrata-node').exists();phase='new_controlled_controller';echo=lib.TCP(('127.0.0.1',0),lib.Echo);r.echo='127.0.0.1:%d'%echo.server_address[1];r.target=lib.http.server.ThreadingHTTPServer(('127.0.0.1',0),lib.Target)
   for s in(echo,r.target):threading.Thread(target=s.serve_forever,daemon=True).start();servers.append(s)
   r.start_controller();r.fixture();servers.append(r.reality);save_restart();event('ordinary_https_admin_login_fixed_rc4_controller')
   phase='genuine_old_signed_install';created=r.http.api('POST','/api/v1/nodes',dict(expected_revision=0,idempotency_key=lib.ident('issue'),name='Static v5 '+meta['platform'],connection_mode='direct',role='node',control_address='127.0.0.1',proxy_address='127.0.0.1'));r.passwords.append(created['token']);lib.write(root/'trusted/controller-ca.pem',created['ca_pem']);shutil.copyfile(base.PKG/'review-key.pub',root/'trusted/release.pub');(root/'trusted/release.pub').chmod(0o600)
   first=r.pool();choices=dict(protocol='vless',listen_address='127.0.0.1',requested_port=0,pool_first=first,pool_last=first+3,advertise_host='127.0.0.1',reality_destination=r.destination,server_names=['test.local'],dns=dict(bootstrap=['127.0.0.1'],resolvers=['127.0.0.1'],ipv6=False),canary=dict(host='127.0.0.1',port=echo.server_address[1]),allowed_next_nodes=[])
   nid=created['node_id'];plan=r.http.api('POST','/api/v1/nodes/'+nid+'/setup-plan',dict(expected_revision=1,idempotency_key=lib.ident('plan'),contract='meshstrata.setup.v1',choices=choices));lib.write(root/'secure/node-setup.input',dict(contract='meshstrata.setup.v1',plan=plan,enrollment_token=created['token']))
   flags=['--trust-key','/trusted/release.pub','--trust-key-sha256',base.KEY,'--installer-sha256','303ebb4fe1fb38d236d0540c9f9da8bf2bf0a9515cbb6cc7e109beb741be3a3d','--controller',r.node_origin,'--ca-file','/trusted/controller-ca.pem','--ca-fingerprint',created['ca_fingerprint'],'--api-endpoint',r.origin.removeprefix('https://'),'--protect-endpoint','127.0.0.1:1999','--approve-local-policy','--input-stdin']
   v=subprocess.run(command(run,a.case,'/bin/sh','-c','exec sh /packages/rc4/roles/node/install.sh "$@" < /secure/node-setup.input','--',*flags),capture_output=True,timeout=120);lib.write(out/'installer.stderr',v.stderr);assert v.returncode==0,'original signed old installer rejected';proof['old_install_receipt']=json.loads(v.stdout)
   reported=r.http.api('GET','/api/v1/nodes/'+nid+'/setup');assert reported['state']=='reported';r.http.api('POST','/api/v1/nodes/'+nid+'/setup-apply',dict(expected_revision=plan['node_revision'],idempotency_key=lib.ident('apply'),contract='meshstrata.setup.v1',plan=reported['plan'],report=reported['report']),status=(202,));ready=lib.wait_for(lambda:r.ready(nid),60);prep=ready['prepared']['preparation'];node=dict(id=nid,dns=prep['dns'],sockets=prep['sockets'],endpoints=[ready['prepared']['hop']['endpoint']]);save_restart();proof['running_old']=assert_running_version(run,a.case,'node',handoff['profiles']['old']['agent'],'i04-q1b-offline','/opt/meshstrata-node/meshstrata-agent');event('genuine_signed_old_install_report_explicit_apply_ready')
  phase='authorization_baseline';auth=AuthorizationBaseline(r);proof['authorization_seed']=auth.seed(node);before=critical_files(run,a.case);lib.write(out/'critical-before.json',before);lib.write(out/'private-authorization.json',dict(route=auth.route,active={k:v for k,v in auth.active.items()if k not in('request','process')},revoked={k:v for k,v in auth.revoked.items()if k not in('request','process')}));checkpoint('old_active_native_forwarding_and_confirmed_revoked_denial')
  phase='formal_upgrade';keys=root/'var/lib/ms-upgrade-keys';keys.mkdir(mode=0o700);key='/var/lib/ms-upgrade-keys/rc4-b16.key';tool('keygen',['--backup-key-file',key]);proof['preflight']=tool('preflight',['--work-dir','/var/lib/msu-a1']);proof['upgrade']=tool('upgrade',['--work-dir','/var/lib/msu-a1','--backup-key-file',key,'--ack-maintenance-window']);assert proof['upgrade']['status']=='upgraded'
  proof['running_new']=assert_running_version(run,a.case,'node',handoff['profiles']['new']['agent'],'i04-b16-local-rc1','/opt/meshstrata-node/meshstrata-agent');assert_two_versions(proof['running_old'],proof['running_new']);checkpoint('real_new_version_same_identity_config_forwarding_and_revocation')
  phase='ordinary_new_service_restart';time.sleep(16);service('restart');checkpoint('new_service_normal_restart_preserves_authorization')
  phase='new_revocation_after_initial_snapshot';profile=r.profile('Post upgrade current-state safe profile');drop,url,cfg=r.subscribe(auth.route,profile);process,request=r.client(cfg);request();cur=r.http.api('GET','/api/v1/subscriptions/'+drop['id']);r.http.api('DELETE','/api/v1/subscriptions/'+drop['id'],dict(expected_revision=cur['revision'],idempotency_key=lib.ident('delete')));lib.wait_for(lambda:all(o['cleanup']=='confirmed'for o in r.http.api('GET','/api/v1/subscriptions/'+drop['id'])['operations']),90);latest=dict(id=drop['id'],url=url,config=cfg,request=request,process=process);lib.write(out/'private-latest-revocation.json',{k:v for k,v in latest.items()if k not in('request','process')});checkpoint('newly_created_then_revoked_identity_confirmed_after_initial_backup')
  phase='formal_current_state_rollback';proof['rollback']=tool('rollback',['--backup-key-file',key,'--ack-maintenance-window']);assert proof['rollback']['status']=='rolled_back';proof['running_rollback_old']=assert_running_version(run,a.case,'node',handoff['profiles']['old']['agent'],'i04-q1b-offline','/opt/meshstrata-node/meshstrata-agent');checkpoint('formal_old_version_rollback_retains_newest_revocation_and_config')
  phase='representative_failure';time.sleep(16);v=tool('resume',['--finish','new','--backup-key-file',key,'--ack-maintenance-window','--test-failpoint',a.failure,'--ack-isolated-test'],False);lib.write(out/'journal-at-failure.json',json.loads((root/'etc/meshstrata-node/.core-upgrade/transaction.json').read_text()))
  if a.failure=='after-agent':
   assert not role_processes(run,a.case,'node');event('injected_partial_switch_service_stopped_journal_retained');proof['resume']=tool('resume',['--finish','new','--backup-key-file',key,'--ack-maintenance-window']);assert proof['resume']['status']=='upgraded';assert_running_version(run,a.case,'node',handoff['profiles']['new']['agent'],'i04-b16-local-rc1','/opt/meshstrata-node/meshstrata-agent');checkpoint('formal_resume_completes_partial_switch_preserves_newest_revocation')
  else:
   proof['automatic_fallback']=assert_running_version(run,a.case,'node',handoff['profiles']['old']['agent'],'i04-q1b-offline','/opt/meshstrata-node/meshstrata-agent');checkpoint('injected_post_start_failure_automatic_old_fallback_current_state_retained')
  proof['final_journal']=json.loads((root/'etc/meshstrata-node/.core-upgrade/transaction.json').read_text());result='pass';phase='complete'
 except BaseException as exc:
  failure=dict(phase=phase,type=type(exc).__name__,message=str(exc)[:300]);lib.write(out/'private-traceback.txt',traceback.format_exc())
 finally:
  try:
   if(root/'etc/meshstrata-node/agent.json').exists():service('stop',False)
   r.close();proof['own_product_processes_stopped']=not role_processes(run,a.case,'node')
  except BaseException as exc:proof['cleanup_error_type']=type(exc).__name__;result='fail'
  for s in servers:s.shutdown();s.server_close()
  evidence=dict(result=result,failure=failure,phase=phase,case=a.case,platform=meta['platform'],seconds=round(time.monotonic()-started,3),candidate_pins=PINS,proof=proof,events=events,commands=commands,private_root=str(out),resources_after=resources(run));lib.write(out/'result.json',evidence);lib.write(run/(a.case+'-v5-result.json'),evidence);print(json.dumps(dict(result=result,phase=phase,failure=failure)))
 return 0 if result=='pass'else 1
if __name__=='__main__':sys.exit(main())
