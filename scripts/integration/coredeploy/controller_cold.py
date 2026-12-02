#!/usr/bin/env python3
"""Independent Controller-only cold recovery; does not bypass failed BOTH install."""
import argparse,contextlib,json,os,pathlib,shlex,signal,subprocess,sys,time,traceback
sys.dont_write_bytecode=True
from environment import ROOT,owned,command
from support import Instance,sha,wait
from prefix import mapped,lib
from journey import processes,state_hashes
def main():
 a=argparse.ArgumentParser();a.add_argument('run',type=pathlib.Path);a.add_argument('platform',choices=['alpine']);args=a.parse_args();run,ram=owned(args.run);out=ram/'alpine-controller-cold2';assert not out.exists();os.umask(0o077);out.mkdir(mode=0o700,exist_ok=True);assert not(out/'result.json').exists();inst=Instance(run,args.platform,out);h=json.loads((run/'reviewed-handoff.json').read_text());prefix=ram/'alpine-prefix1';session=json.loads((prefix/'private-session.json').read_text());old=json.loads((ram/'alpine-journey2/result.json').read_text());assert old['failure']['first_step']=='formal_both_continue';proof={};events=[];phase='cold_source_check';result='fail';failure=None;proc=None;started=time.monotonic()
 def event(step):events.append(dict(step=step,at=lib.stamp()));lib.write(out/'events.json',events);print(step,flush=True)
 def call(key,values=None,label=None):
  inst.disk(anticipated=72<<20);v=inst.cli(*mapped(h,key,values),check=False,timeout=180);lib.write(out/((label or key)+'.stdout'),v.stdout);lib.write(out/((label or key)+'.stderr'),v.stderr);assert v.returncode==0,'official '+key+' exit '+str(v.returncode);return json.loads(v.stdout)
 try:
  assert not any(processes(inst.root,k)for k in('meshstrata-controller','meshstrata-agent','mihomo'));before=state_hashes(inst.root);proof['source_hashes']=before
  for d in('separate-recovery-keys','private-backups'):(inst.root/d).mkdir(mode=0o700,exist_ok=True);(inst.root/d).chmod(0o700)
  phase='formal_controller_only_cold_backup';call('recovery-keygen');proof['backup']=call('backup',{'--output':'/private-backups/controller-only.msb'});assert proof['backup']['components']==1 and before==state_hashes(inst.root);event('Alpine_exact_new_profile_Controller_only_cold_backup_source_unchanged')
  phase='formal_empty_controller_target_restore';target='/srv/controller-only-recovered';assert not(inst.root/target.lstrip('/')).exists();proof['restore']=call('restore',{'--input':'/private-backups/controller-only.msb','--target':target});assert proof['restore']['components']==1 and before==state_hashes(inst.root);event('Alpine_Controller_only_empty_target_restore_approved_composite_profile')
  phase='ordinary_Controller_original_UID';account=json.loads((prefix/'result.json').read_text())['proof']['service']['account'];cmd=shlex.join(['/controller-delta/meshstrata-controller','run','-config',target+'/controller/config.json']);proc=lib.Owned(command(run,args.platform,'/bin/su','-s','/bin/sh','-c',cmd,account),out/'restored-controller.log');http=lib.HTTP(session['origin'],inst.root/'secure/web-ca.pem');wait(lambda:http.api('GET','/readyz'),45);http.api('POST','/api/v1/auth/login',dict(username='admin',password=session['password']),status=(204,));http.csrf=http.api('GET','/api/v1/auth/session')['csrf_token'];node=json.loads((inst.root/'secure/node-setup.input').read_text())['plan']['node_id'];dto=http.api('GET','/api/v1/nodes/'+node);assert dto.get('id',dto.get('node_id'))==node;proof['restored_process']=processes(inst.root,'meshstrata-controller');assert len(proof['restored_process'])==1 and proof['restored_process'][0]['sha256']==h['roles']['controller']['sha256'];expected=json.loads((prefix/'result.json').read_text())['proof']['service']['process']['uid'];assert proof['restored_process'][0]['uid']==expected;proof['ordinary_original_UID_login_and_pending_catalog_record']=True;event('Alpine_Controller_only_restored_original_UID_HTTPS_admin_login_catalog_record');result='pass';phase='complete'
 except BaseException as exc:failure=dict(first_step=phase,type=type(exc).__name__);lib.write(out/'private-traceback.txt',traceback.format_exc())
 finally:
  for item in processes(inst.root,'meshstrata-controller'):
   with contextlib.suppress(ProcessLookupError):os.kill(item['pid'],signal.SIGTERM)
  with contextlib.suppress(Exception):wait(lambda:not processes(inst.root,'meshstrata-controller'),15)
  if proc:
   with contextlib.suppress(Exception):proc.stop()
  proof['own_processes_stopped']=not processes(inst.root,'meshstrata-controller');data=dict(result=result,failure=failure,phase=phase,proof=proof,events=events,seconds=round(time.monotonic()-started,6),private_output=str(out),boundary='Controller-only data restore and original UID ordinary CLI; no Node install, runtime or business claim; preceding BOTH failure remains');lib.write(out/'result.json',data);lib.write(run/'alpine-controller-cold-result.json',data);print(json.dumps(dict(result=result,failure=failure)))
 return 0 if result=='pass'else 1
if __name__=='__main__':raise SystemExit(main())
