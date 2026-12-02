#!/usr/bin/env python3
"""Real signed composite Controller installation in an OWN platform root."""
import argparse,hashlib,importlib.util,json,os,pathlib,secrets,ssl,subprocess,sys,threading,time,traceback
sys.dont_write_bytecode=True
from environment import ROOT,owned,target
from support import Instance,sha,wait
def module(name,path):
 s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
old=module('deploy_b17probe',ROOT/'scripts/integration/b17service/probe.py');lib=old.lib
def mapped(h,key,values=None):
 mapping={h['directory']:'/addon',str(ROOT/'.local/b16rc-delivery/meshstrata-b16-local-rc1'):'/candidate',h['roles']['controller']['directory']:'/controller-delta'};args=[]
 for arg in h['commands'][key]:
  for src,dest in mapping.items():
   if arg==src or arg.startswith(src+'/'):arg=dest+arg[len(src):];break
  args.append(arg)
 for flag,value in(values or{}).items():
  if flag in args:args[args.index(flag)+1]=str(value)
  else:args.extend([flag,str(value)])
 return args
def bind(inst,h):
 inst.bind_candidate(ROOT/'.local/b16rc-delivery/meshstrata-b16-local-rc1')
 for src,dest in[(h['directory'],'addon'),(h['roles']['controller']['directory'],'controller-delta')]:
  (inst.root/dest).mkdir(mode=0o755,exist_ok=True);inst.ns_mount('mount','--bind',src,inst.root/dest);inst.ns_mount('mount','-o','remount,bind,ro',inst.root/dest)
def call(inst,h,key,out,values=None,stdin=None,expected=0,label=None):
 v=inst.cli(*mapped(h,key,values),stdin=stdin,check=False,timeout=180);(out/((label or key)+'.stdout')).write_bytes(v.stdout);(out/((label or key)+'.stderr')).write_bytes(v.stderr);assert v.returncode==expected,'official '+key+' exit '+str(v.returncode);return json.loads(v.stdout)if v.stdout else None
def main():
 a=argparse.ArgumentParser();a.add_argument('run',type=pathlib.Path);a.add_argument('platform',choices=['ubuntu','alpine']);a.add_argument('--name',default='prefix1');args=a.parse_args();run,ram=owned(args.run);out=ram/(args.platform+'-'+args.name);assert not out.exists();os.umask(0o077);out.mkdir(mode=0o700);h=json.loads((run/'reviewed-handoff.json').read_text());inst=Instance(run,args.platform,out);result='fail';phase='bind_verified_roles';failure=None;proof={};events=[];echo=None;started=time.monotonic()
 def event(step,**data):events.append(dict(step=step,at=lib.stamp(),**data));(out/'events.json').write_text(json.dumps(events,indent=2));print(args.platform+' '+step,flush=True)
 try:
  inst.disk(anticipated=88<<20);bind(inst,h);proof['verify']=call(inst,h,'verify',out);proof['check']=call(inst,h,'check_systemd'if args.platform=='ubuntu'else'check_openrc',out);event('official_new_entry_verified_all_three_signed_roles_inside_platform')
  if args.platform=='alpine':assert inst.cli('sh','-c','command -v openssl',check=False).returncode!=0;proof['no_OpenSSL']=True
  sec=inst.root/'secure';sec.chmod(0o700);pin=old.tls(out/'test-tls')
  for src,dest in[('ca.pem','web-ca.pem'),('web.pem','web-cert.pem'),('web.key','web-key.pem')]:p=sec/dest;p.write_bytes((out/'test-tls'/src).read_bytes());p.chmod(0o600)
  web,control=lib.port(),lib.port();origin='https://127.0.0.1:'+str(web);node_origin='https://127.0.0.1:'+str(control);password=secrets.token_urlsafe(24);inst.secrets.append(password);echo=lib.TCP(('127.0.0.1',0),lib.Echo);threading.Thread(target=echo.serve_forever,daemon=True).start();values={'--public-origin':origin,'--listen':'127.0.0.1:'+str(web),'--control-origin':node_origin,'--control-listen':'127.0.0.1:'+str(control),'--canary':'127.0.0.1:'+str(echo.server_address[1]),'--tls-mode':'import','--tls-cert-file':'/secure/web-cert.pem','--tls-key-file':'/secure/web-key.pem','--web-ca-file':'/secure/web-ca.pem','--web-ca-fingerprint':pin}
  phase='formal_controller_install';installed=call(inst,h,'install_controller',out,values,stdin=json.dumps(dict(username='admin',password=password)).encode());assert installed['state']=='controller_installed'and installed['controller_https_ready'];http=lib.HTTP(origin,sec/'web-ca.pem');wait(lambda:http.api('GET','/readyz'));http.api('POST','/api/v1/auth/login',dict(username='admin',password=password),status=(204,));http.csrf=http.api('GET','/api/v1/auth/session')['csrf_token'];proof['service']=inst.service_snapshot('controller',h['roles']['controller']['sha256']);assert proof['service']['process']['uid']!=0 and proof['service']['process']['stdout_stderr_null'];assert proof['service']['template_sha256']==h['templates']['meshstrata-controller.service'if args.platform=='ubuntu'else'meshstrata-controller.openrc'];proof['manifest_sha256']=sha(inst.root/'etc/meshstrata-controller/install-state.json');proof['intent_sha256']=sha(inst.root/'etc/meshstrata-controller/.meshstrata-controller-install');proof['install_state']=json.loads((inst.root/'etc/meshstrata-controller/install-state.json').read_text());proof['versions']=dict(controller=json.loads(inst.cli('/opt/meshstrata-controller/meshstrata-controller','version').stdout));event('normal_installed_dedicated_UID_Controller_exact_executable_template_manifest_HTTPS_login')
  phase='formal_both_first';v=call(inst,h,'install_both_first',out,values,stdin=b'',expected=3);assert v['state']=='node_setup_required'and not v['node_installed'];proof['both_first_exit3']=True;event('same_new_profile_both_first_exit3_requires_node_setup')
  (out/'private-session.json').write_text(json.dumps(dict(password=password,origin=origin,node_origin=node_origin,canary=echo.server_address[1],platform=args.platform,public_values=values),indent=2));(out/'private-session.json').chmod(0o600);result='pass_controller_only_and_both_prefix';phase='complete'
 except BaseException as exc:failure=dict(first_step=phase,type=type(exc).__name__);(out/'private-traceback.txt').write_text(traceback.format_exc())
 finally:
  if echo:echo.shutdown();echo.server_close()
  data=dict(result=result,failure=failure,phase=phase,proof=proof,events=events,seconds=round(time.monotonic()-started,6),private_output=str(out));(out/'result.json').write_text(json.dumps(data,indent=2));(run/(args.platform+'-'+args.name+'-result.json')).write_text(json.dumps(data,indent=2));print(json.dumps(dict(result=result,failure=failure)))
 return 0 if result.startswith('pass_')else 1
if __name__=='__main__':raise SystemExit(main())
