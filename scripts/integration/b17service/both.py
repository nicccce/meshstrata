#!/usr/bin/env python3
"""Continue actual BOTH with unchanged UI input, then independent lifecycles."""
import argparse,base64,contextlib,hashlib,importlib.util,json,os,ssl,subprocess,sys,threading,time,traceback
from pathlib import Path
sys.dont_write_bytecode=True
from environment import ROOT,owned,target
from support import Instance,sha,wait
from probe import translate
spec=importlib.util.spec_from_file_location('q1a',ROOT/'scripts/integration/i04q1a/local.py');q=importlib.util.module_from_spec(spec);spec.loader.exec_module(q);lib=q.lib

def main():
 p=argparse.ArgumentParser();p.add_argument('--run',type=Path,required=True);p.add_argument('--platform',choices=['ubuntu','alpine'],required=True);p.add_argument('--source',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args();envrun=owned(a.run);out=a.out.resolve();source=a.source.resolve();assert out.parent==envrun and source.parent==envrun and not out.exists();os.umask(0o077);os.environ['GOMAXPROCS']='2';out.mkdir(mode=0o700);(out/'browser').mkdir(mode=0o700)
 h=json.loads((envrun/'candidate-accepted.json').read_text());prior=json.loads((source/'result.json').read_text());assert prior['result']=='pass_controller_prefix_node_continuation_pending'and prior['addon_sha256']==h['addon_sha256'];session=json.loads((source/'private-session.json').read_text());inst=Instance(envrun,a.platform,out);inst.secrets.append(session['password']);events=[];phase='restore_own_Controller';failure=None;result='fail';echo=None;run=q.Run(out,Path(h['fixed_product']['directory'])/'roles/node/meshstrata-controller',Path(h['fixed_product']['directory'])/'roles/node/meshstrata-agent',Path(h['fixed_product']['directory'])/'roles/node/mihomo');begin=time.monotonic();proofs={}
 def event(step,**data):events.append(dict(step=step,at=lib.stamp(),**data));(out/'events.json').write_text(json.dumps(events,indent=2));print(a.platform+' '+step,flush=True)
 def call(key,expected=0,values=None,omit=(),label=None):
  args=translate(h,key,values)
  for flag in omit:
   while flag in args:i=args.index(flag);del args[i:i+2]
  v=inst.cli(*args,check=False,timeout=160);raw=v.stdout+v.stderr
  for s in inst.secrets:
   if s:raw=raw.replace(s.encode(),b'[redacted]')
  (out/((label or key)+'.log')).write_bytes(raw);assert v.returncode==expected,'official '+key+' returned '+str(v.returncode)+' expected '+str(expected)
  return json.loads(v.stdout)if v.stdout else None
 def controller_keys():
  return {p.name:sha(p)for p in(inst.root/'etc/meshstrata-controller/keys').iterdir()if p.is_file()}
 try:
  inst.bind_candidate(h['fixed_product']['directory']);inst.ns_mount('mount','--bind',h['addon_directory'],inst.root/'addon');inst.ns_mount('mount','-o','remount,bind,ro',inst.root/'addon');call('verify');call('controller_start')
  run.origin=session['origin'];run.node_origin=session['node_origin'];run.password=session['password'];run.passwords.append(run.password);run.http=lib.HTTP(run.origin,inst.root/'secure/web-ca.pem');run.login();keys=controller_keys();assert keys==json.loads((source/'resume.json').read_text())['keys']
  echo=lib.TCP(('127.0.0.1',session['canary']),lib.Echo);threading.Thread(target=echo.serve_forever,daemon=True).start();run.echo='127.0.0.1:'+str(session['canary']);run.fixture();event('same_Controller_identity_CA_admin_and_both_exit3_prefix_resumed',source=str(source))
  phase='real_UI_node_plan_and_input';metadata=dict(root=str(ROOT),output=str(out/'browser'),origin=run.origin,password=run.password,node_origin=run.node_origin,platform=a.platform,web_cert_file=str(inst.root/'etc/meshstrata-controller/keys/web-cert.pem'),frontend_asset_sha256=json.loads((Path(h['fixed_product']['directory'])/'ui/frontend-manifest.json').read_text()),pool=run.pool(),destination=run.destination,canary=session['canary'],product_key_sha256=h['fixed_product']['key_file_sha256'],installer_sha256=sha(Path(h['fixed_product']['directory'])/'roles/node/meshstrata-installer'))
  (out/'browser-input.json').write_text(json.dumps(metadata));environ=dict(os.environ,LD_LIBRARY_PATH=str(ROOT/'.local/browser-check/libs/usr/lib/x86_64-linux-gnu'),FONTCONFIG_FILE=str(ROOT/'.local/browser-check/fonts.conf'))
  with(out/'browser.log').open('wb')as log:p=subprocess.run(['node',str(Path(__file__).with_name('node-ui.mjs')),str(out/'browser-input.json')],stdout=log,stderr=log,env=environ,timeout=180)
  browser=json.loads((out/'browser/result.json').read_text());assert p.returncode==0 and browser['result']=='pass','real UI Node plan/input failed';data=json.loads((out/'browser/node-data.json').read_text());node=data['node_id'];generated=json.loads((out/'browser/node-setup.input').read_text());inst.secrets.append(generated['enrollment_token']);run.passwords.append(generated['enrollment_token'])
  sec=inst.root/'secure';inputfile=sec/'node-setup.input';inputfile.write_bytes((out/'browser/node-setup.input').read_bytes());inputfile.chmod(0o600);ca=sec/'node-control-ca.pem';ca.write_bytes((out/'browser/node-control-ca.pem').read_bytes());ca.chmod(0o600);assert sha(inputfile)==data['input_sha256'];assert hashlib.sha256(ssl.PEM_cert_to_DER_cert(ca.read_text())).hexdigest()==data['ca_fingerprint'];event('installed_Controller_actual_UI_plan_and_restricted_input_unmodified_transfer',browser=browser,input_sha256=data['input_sha256'])
  phase='official_both_continue_restricted_node_input';disk=inst.disk(anticipated=sum((Path(h['fixed_product']['directory'])/'roles/node'/n).stat().st_size for n in ('meshstrata-agent','meshstrata-controller','mihomo')))
  v=call('both_continue',values={'--node-input':'/secure/node-setup.input','--node-ca-file':'/secure/node-control-ca.pem','--node-ca-fingerprint':data['ca_fingerprint'],'--api-endpoint':run.origin.removeprefix('https://'),'--protect-endpoint':run.node_origin.removeprefix('https://')});assert v['state']=='both_installed'and v['node_installed']
  assert sha(inputfile)==data['input_sha256'];cfg=json.loads((inst.root/'etc/meshstrata-node/agent.json').read_text());assert cfg['control']['node_id']==node and cfg['control']['controller_url']==run.node_origin
  reported=run.http.api('GET','/api/v1/nodes/'+node+'/setup');assert reported['state']=='reported';run.http.api('POST','/api/v1/nodes/'+node+'/setup-apply',dict(expected_revision=data['plan']['node_revision'],idempotency_key=lib.ident('apply'),contract='meshstrata.setup.v1',plan=reported['plan'],report=reported['report']),status=(202,));lib.wait_for(lambda:run.ready(node),45)
  proofctl=inst.service_snapshot('controller',h['fixed_product']['controller_sha256']);proofnode=inst.service_snapshot('agent',sha(Path(h['fixed_product']['directory'])/'roles/node/meshstrata-agent'));assert proofnode['process']['stdout_stderr_null']and proofctl['process']['stdout_stderr_null'];assert proofnode['process']['uid']!=proofctl['process']['uid'];assert proofnode['process']['uid']!=0;identity=inst.identity_hashes();proofs['initial']=dict(controller=proofctl,node=proofnode);event('both_formal_services_distinct_UID_exact_roles_real_report_apply_current_ready',proof=proofs['initial'],space=disk)
  phase='both_repeat_without_credentials_or_node_input';before_pid=proofnode['process']['pid'];v=call('both_continue',omit=('--node-input','--node-ca-file','--node-ca-fingerprint','--api-endpoint','--protect-endpoint'),label='both-repeat-no-input');assert v['state']=='both_installed';assert inst.processes('agent',proofnode['process']['sha256'])[0]['pid']==before_pid and inst.identity_hashes()==identity;assert keys==controller_keys();event('both_identical_repeat_without_password_or_node_input_preserves_running_node_identity')
  phase='independent_Controller_stop_Agent_remains';call('controller_stop');assert not inst.processes('controller',h['fixed_product']['controller_sha256']);assert inst.processes('agent',proofnode['process']['sha256'])[0]['pid']==before_pid;assert inst.agent_health()['status']=='ok';call('node_health');event('stop_Controller_keeps_same_Agent_service_PID_and_local_health_not_forwarding_claim')
  phase='Controller_restore_same_node_reconnect';call('controller_start');run.login();lib.wait_for(lambda:run.http.api('GET','/api/v1/nodes/'+node)['control']=='online',45);assert inst.processes('agent',proofnode['process']['sha256'])[0]['pid']==before_pid and inst.identity_hashes()==identity;assert keys==controller_keys();event('normal_Controller_restore_same_running_node_authenticated_reconnect_same_identity')
  phase='independent_Agent_stop_Controller_remains';ctlpid=inst.processes('controller',h['fixed_product']['controller_sha256'])[0]['pid'];call('node_stop');assert not inst.processes('agent',proofnode['process']['sha256']);assert inst.processes('controller',h['fixed_product']['controller_sha256'])[0]['pid']==ctlpid;assert run.http.api('GET','/readyz')['status']=='ready';run.login();call('controller_health');event('stop_Agent_keeps_same_Controller_PID_normal_HTTPS_admin_and_health')
  phase='normal_Agent_restore';call('node_start');lib.wait_for(lambda:run.http.api('GET','/api/v1/nodes/'+node)['control']=='online',45);lib.wait_for(lambda:run.ready(node),45);assert inst.identity_hashes()==identity;assert keys==controller_keys();proofs['restored']=dict(controller=inst.service_snapshot('controller',h['fixed_product']['controller_sha256']),node=inst.service_snapshot('agent',proofnode['process']['sha256']));status=call('status');assert status['controller_active']and status['node_active']and status['node_owned'];event('both_normal_restore_same_identity_current_ready_and_official_status',proof=proofs['restored'],manifest_sha256=sha(inst.root/'etc/meshstrata-controller/install-state.json'))
  if a.platform=='alpine':assert inst.cli('sh','-c','command -v openssl',check=False).returncode!=0;event('Alpine_entire_service_and_input_flow_without_OpenSSL')
  result='pass'
 except Exception as error:
  failure=dict(first_step=phase,type=type(error).__name__);raw=traceback.format_exc()
  for s in inst.secrets:
   if s:raw=raw.replace(s,'[redacted]')
  (out/'private-error.txt').write_text(raw)
 finally:
  if echo:echo.shutdown();echo.server_close()
  if hasattr(run,'reality'):run.reality.shutdown();run.reality.server_close()
  vals=inst.secrets+list(getattr(getattr(run,'http',None),'secrets',[]));f=out/'browser/secrets.json'
  if f.exists():vals.extend(base64.b64decode(s).decode()for s in json.loads(f.read_text())['values'])
  for relative,key in [('var/lib/meshstrata-node/setup/material.json','private'),('var/lib/meshstrata-node/identity/management-identity.json','key_der')]:
   p=inst.root/relative
   if p.exists():vals.append(json.loads(p.read_text())[key])
  patterns=[v for s in vals if s for b in [s.encode()]for v in [b,base64.b64encode(b),b.hex().encode()]];logs=list(out.rglob('*.log'));findings=[str(p.relative_to(out))for p in logs if any(v in p.read_bytes()for v in patterns)];assert not findings
  (out/'result.json').write_text(json.dumps(dict(result=result,failure=failure,events=events,proofs=proofs,controller_prefix=str(source),addon_sha256=h['addon_sha256'],seconds=round(time.monotonic()-begin,3),space_after=inst.disk(reserve=0),log_scan=dict(files=len(logs),patterns=len(patterns),findings=findings),boundary='real init services and authenticated node control/current observation; no forwarding or backup matrix repeated'),indent=2));print(a.platform+' BOTH result '+result,flush=True)
 return 0 if result=='pass'else 1
if __name__=='__main__':raise SystemExit(main())
