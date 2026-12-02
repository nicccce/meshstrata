#!/usr/bin/env python3
"""Actual Controller-only prefix and BOTH admission, one own platform."""
import argparse,contextlib,hashlib,importlib.util,json,os,secrets,ssl,subprocess,sys,threading,time,traceback
from pathlib import Path
sys.dont_write_bytecode=True
from environment import ROOT,owned,target
from support import Instance,sha,wait
spec=importlib.util.spec_from_file_location('q1a',ROOT/'scripts/integration/i04q1a/local.py');q=importlib.util.module_from_spec(spec);spec.loader.exec_module(q);lib=q.lib

def tls(folder):
 folder.mkdir(mode=0o700)
 commands=[['req','-x509','-newkey','ec','-pkeyopt','ec_paramgen_curve:P-256','-nodes','-keyout',folder/'ca.key','-out',folder/'ca.pem','-days','2','-subj','/CN=B17 owned test CA','-addext','basicConstraints=critical,CA:TRUE','-addext','keyUsage=critical,keyCertSign,cRLSign'],['req','-new','-newkey','ec','-pkeyopt','ec_paramgen_curve:P-256','-nodes','-keyout',folder/'web.key','-out',folder/'web.csr','-subj','/CN=127.0.0.1'],['x509','-req','-in',folder/'web.csr','-CA',folder/'ca.pem','-CAkey',folder/'ca.key','-CAcreateserial','-out',folder/'web.pem','-days','1','-extfile',folder/'ext.cnf']]
 (folder/'ext.cnf').write_text('subjectAltName=IP:127.0.0.1\nbasicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature\nextendedKeyUsage=serverAuth\n')
 for args in commands:assert subprocess.run(['openssl',*map(str,args)],capture_output=True).returncode==0
 return hashlib.sha256(ssl.PEM_cert_to_DER_cert((folder/'ca.pem').read_text())).hexdigest()
def translate(h,key,values=None):
 a=Path(h['addon_directory']);rc=Path(h['fixed_product']['directory']);args=[]
 for arg in h['commands'][key]:args.append(arg.replace(str(a),'/addon').replace(str(rc),'/candidate'))
 for flag,value in(values or{}).items():
  if flag in args:args[args.index(flag)+1]=str(value)
  else:args += [flag,str(value)]
 return args

def main():
 p=argparse.ArgumentParser();p.add_argument('--run',type=Path,required=True);p.add_argument('--platform',choices=['ubuntu','alpine'],required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--resume-source',type=Path);a=p.parse_args();run=owned(a.run);out=a.out.resolve();assert out.parent==run and not out.exists();os.umask(0o077);os.environ['GOMAXPROCS']='2';out.mkdir(mode=0o700);h=json.loads((run/'candidate-accepted.json').read_text());inst=Instance(run,a.platform,out);events=[];phase='bind_signed_inputs';failure=None;result='fail';start=time.monotonic();echo=None;cfg=None
 def event(step,**data):events.append(dict(step=step,at=lib.stamp(),**data));(out/'events.json').write_text(json.dumps(events,indent=2));print(a.platform+' '+step,flush=True)
 def call(key,expected=0,values=None,stdin=None,label=None):
  args=translate(h,key,values);p=inst.cli(*args,check=False,stdin=stdin,timeout=150)
  name=label or key;raw=p.stdout+p.stderr
  for secret in inst.secrets:
   if secret:raw=raw.replace(secret.encode(),b'[redacted]')
  (out/(name+'.log')).write_bytes(raw)
  assert p.returncode==expected,'official command '+key+' returned '+str(p.returncode)+' expected '+str(expected)
  return json.loads(p.stdout)if p.stdout else None
 def keyhashes():
  folder=inst.root/'etc/meshstrata-controller/keys';return {f.name:sha(f)for f in folder.iterdir()if f.is_file()}
 try:
  inst.disk(anticipated=35<<20);inst.bind_candidate(h['fixed_product']['directory']);(inst.root/'addon').mkdir(mode=0o755,exist_ok=True);inst.ns_mount('mount','--bind',h['addon_directory'],inst.root/'addon');inst.ns_mount('mount','-o','remount,bind,ro',inst.root/'addon');call('verify');event('same_signed_addon_and_frozen_B16_verified_inside_real_platform')
  sec=inst.root/'secure';sec.chmod(0o700)
  if a.resume_source:
   assert a.resume_source.resolve().parent==run
   previous=json.loads((a.resume_source/'private-session.json').read_text());origin=previous['origin'];node_origin=previous['node_origin'];web=int(origin.rsplit(':',1)[1]);control=int(node_origin.rsplit(':',1)[1]);password=previous['password'];canary=previous['canary'];pin=hashlib.sha256(ssl.PEM_cert_to_DER_cert((sec/'web-ca.pem').read_text())).hexdigest();event('same_original_install_intent_policy_CA_and_admin_input_resumed_after_fixture_fix')
  else:
   pin=tls(out/'test-tls')
   for source,dest in [('ca.pem','web-ca.pem'),('web.pem','web-cert.pem'),('web.key','web-key.pem')]:p=sec/dest;p.write_bytes((out/'test-tls'/source).read_bytes());p.chmod(0o600)
   web,control=lib.port(),lib.port();origin='https://127.0.0.1:'+str(web);node_origin='https://127.0.0.1:'+str(control);password=secrets.token_urlsafe(24);canary=0
  echo=lib.TCP(('127.0.0.1',canary),lib.Echo);threading.Thread(target=echo.serve_forever,daemon=True).start();inst.secrets.append(password);session=dict(password=password,origin=origin,node_origin=node_origin,canary=echo.server_address[1],platform=a.platform,web_ca_file=str(sec/'web-ca.pem'));(out/'private-session.json').write_text(json.dumps(session))
  values={'--public-origin':origin,'--listen':'127.0.0.1:'+str(web),'--control-origin':node_origin,'--control-listen':'127.0.0.1:'+str(control),'--canary':'127.0.0.1:'+str(echo.server_address[1]),'--tls-mode':'import','--tls-cert-file':'/secure/web-cert.pem','--tls-key-file':'/secure/web-key.pem','--web-ca-file':'/secure/web-ca.pem','--web-ca-fingerprint':pin}
  phase='official_controller_only_install';installed=call('controller_only_install',values=values,stdin=json.dumps(dict(username='admin',password=password)).encode());assert installed['state']=='controller_installed'and installed['controller_https_ready']and installed['administrator_initialized']
  cfg=json.loads((inst.root/'etc/meshstrata-controller/controller.json').read_text());http=lib.HTTP(origin,sec/'web-ca.pem')
  def login():http.api('POST','/api/v1/auth/login',dict(username='admin',password=password),status=(204,));http.csrf=http.api('GET','/api/v1/auth/session')['csrf_token']
  wait(lambda:http.api('GET','/readyz'));login();proof=inst.service_snapshot('controller',h['fixed_product']['controller_sha256']);assert proof['account']=='meshstrata-controller'and proof['process']['uid']!=0 and proof['process']['stdout_stderr_null'];wanted=h['templates']['meshstrata-controller.service'if a.platform=='ubuntu'else'meshstrata-controller.openrc'];assert proof['template_sha256']==wanted;assert not(inst.root/'etc/meshstrata-node').exists()
  manifest=inst.root/'etc/meshstrata-controller/install-state.json';intent=inst.root/'etc/meshstrata-controller/.meshstrata-controller-install';event('controller_only_real_dedicated_service_https_CA_validated_login_health_exact_process_template_manifest',proof=proof,manifest_sha256=sha(manifest),intent_sha256=sha(intent))
  created=http.api('POST','/api/v1/nodes',dict(expected_revision=0,idempotency_key=lib.ident('marker'),name='B17 persistence marker '+a.platform,connection_mode='direct',role='node',control_address='127.0.0.1',proxy_address='127.0.0.1'));inst.secrets.append(created['token']);key=created['node_id'];before=keyhashes();before_cfg=sha(inst.root/'etc/meshstrata-controller/controller.json')
  phase='controller_normal_restart_persistence';inst.started['controller']=time.monotonic();time.sleep(15.2);call('controller_restart');wait(lambda:http.api('GET','/readyz'));login();assert http.api('GET','/api/v1/nodes/'+key)['name']=='B17 persistence marker '+a.platform;assert before==keyhashes()and before_cfg==sha(inst.root/'etc/meshstrata-controller/controller.json');event('controller_normal_restart_preserves_admin_record_CA_keys_configuration')
  phase='controller_repeat_install';repeat=call('controller_only_install',values=values,stdin=b'',label='controller-repeat');assert repeat['controller_https_ready']and repeat['administrator_initialized'];login();assert before==keyhashes();assert http.api('GET','/api/v1/nodes/'+key)['revision']==created['revision'];event('controller_identical_repeat_no_password_reset_or_key_rotation')
  phase='both_first_without_node_input';pending=call('both_first_install',expected=3,values=values,stdin=b'');assert pending['state']=='node_setup_required'and pending['controller_initialized']and pending['node_installed']is False;assert not(inst.root/'etc/meshstrata-node').exists();event('both_official_first_stage_exit3_initialized_Controller_node_setup_required')
  (out/'resume.json').write_text(json.dumps(dict(source=str(out),marker_node=key,keys=before,config_sha256=before_cfg,public_values=values)))
  result='pass_controller_prefix_node_continuation_pending'
 except Exception as exc:
  failure=dict(first_step=phase,type=type(exc).__name__);raw=traceback.format_exc()
  for value in inst.secrets:
   if value:raw=raw.replace(value,'[redacted]')
  (out/'private-error.txt').write_text(raw)
 finally:
  if echo:echo.shutdown();echo.server_close()
  vals=inst.secrets+list(getattr(locals().get('http'),'secrets',[]));patterns=[p for s in vals if s for b in [s.encode()]for p in [b,__import__('base64').b64encode(b),b.hex().encode()]];logs=list(out.glob('*.log'));findings=[p.name for p in logs if any(v in p.read_bytes()for v in patterns)];assert not findings
  (out/'result.json').write_text(json.dumps(dict(result=result,failure=failure,resume_source=str(a.resume_source)if a.resume_source else None,events=events,seconds=round(time.monotonic()-start,3),addon_sha256=h['addon_sha256'],controller_sha256=h['fixed_product']['controller_sha256'],log_scan=dict(files=len(logs),patterns=len(patterns),findings=findings)),indent=2));print(a.platform+' Controller prefix '+result,flush=True)
 return 1 if failure else 0
if __name__=='__main__':raise SystemExit(main())
