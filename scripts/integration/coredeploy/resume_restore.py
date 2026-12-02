#!/usr/bin/env python3
"""Resume only ordinary CLI restore validation after proven mount-view fixture fix."""
import argparse,contextlib,json,os,pathlib,signal,ssl,subprocess,sys,threading,time,traceback
sys.dont_write_bytecode=True
from environment import ROOT,owned
from support import Instance,sha,wait
from journey import q,lib,processes,view_command,native_rejected
def main():
 p=argparse.ArgumentParser();p.add_argument('run',type=pathlib.Path);p.add_argument('platform',choices=['ubuntu','alpine']);a=p.parse_args();run,ram=owned(a.run);prior_dir=ram/(a.platform+'-journey1');prior=json.loads((prior_dir/'result.json').read_text());assert prior['failure']==dict(first_step='empty_restore_view_original_UID_CLI',type='AssertionError');out=ram/(a.platform+'-resume1');assert not out.exists();os.umask(0o077);out.mkdir(mode=0o700);inst=Instance(run,a.platform,out);session=json.loads((ram/(a.platform+'-prefix1')/'private-session.json').read_text());business=json.loads((prior_dir/'private-business.json').read_text());h=json.loads((run/'reviewed-handoff.json').read_text());proof=dict(prior['proof']);events=[];servers=[];restored=[];result='fail';failure=None;phase='same_restored_image_view';started=time.monotonic();view=ram/(a.platform+'-recovery-view');r=q.Run(out,pathlib.Path(h['roles']['controller']['directory'])/'meshstrata-controller',ROOT/'.local/b16rc-delivery/meshstrata-b16-local-rc1/roles/node/meshstrata-agent',ROOT/'.local/b16rc-delivery/meshstrata-b16-local-rc1/roles/node/mihomo');r.origin=session['origin'];r.node_origin=session['node_origin'];r.password=session['password'];r.passwords.append(r.password);r.http=lib.HTTP(r.origin,inst.root/'secure/web-ca.pem');roles=proof['services'];accounts={k:roles[k]['account']for k in('controller','node')}
 def event(step,**data):events.append(dict(step=step,at=lib.stamp(),seconds=round(time.monotonic()-started,6),**data));lib.write(out/'events.json',events);print(a.platform+' '+step,flush=True)
 try:
  assert not any(processes(inst.root,k)for k in('meshstrata-controller','meshstrata-agent','mihomo'));assert proof['archive_sha256']==sha(inst.root/'private-backups/controller.msb');image=inst.root/'srv/recovered';assert proof['restored_image_hashes']=={str(p.relative_to(image)):sha(p)for p in image.rglob('*')if p.is_file()};assert proof['restore_receipt']==json.loads((image/'restore-receipt.json').read_text());event('same_installed_roles_backup_receipt_and_unstarted_restored_image_reused_no_new_identity')
  echo=lib.TCP(('127.0.0.1',session['canary']),lib.Echo);r.echo='127.0.0.1:'+str(session['canary']);r.target=lib.http.server.ThreadingHTTPServer(('127.0.0.1',0),lib.Target);servers=[echo,r.target];cfg=json.loads((inst.root/'etc/meshstrata-node/agent.json').read_text());dest=[]
  def walk(v):
   if isinstance(v,dict):
    for k,x in v.items():
     if k=='reality_destination'and isinstance(x,str)and x:dest.append(x)
     walk(x)
   elif isinstance(v,list):
    for x in v:walk(x)
  walk(cfg);dest=list(set(dest));assert len(dest)==1;address,port=dest[0].rsplit(':',1);context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);context.load_cert_chain(prior_dir/'tls-fixture/cert.pem',prior_dir/'tls-fixture/key.pem');r.reality=lib.TCP((address,int(port)),lib.Reality);r.reality.context=context;servers.append(r.reality)
  for s in servers:threading.Thread(target=s.serve_forever,daemon=True).start()
  (out/'controller-keys').mkdir(mode=0o700);(out/'controller-keys/web-ca.pem').write_bytes((inst.root/'secure/web-ca.pem').read_bytes())
  def ordinary(binary,config,account,label):
   proc=lib.Owned(view_command(inst,view,'/bin/su','-s','/bin/sh','-c',__import__('shlex').join([binary,'run','-config',config]),account),out/(label+'.log'));restored.append(proc);return proc
  phase='ordinary_restored_Controller_original_UID';ordinary('/controller-delta/meshstrata-controller','/srv/recovered/controller/config.json',accounts['controller'],'restored-controller');lib.wait_for(lambda:r.http.api('GET','/readyz'),45);r.http.api('GET','/api/v1/auth/session',status=(401,));r.login();event('ordinary_original_UID_restored_Controller_CA_validated_admin_login')
  phase='ordinary_restored_Node_original_UID';ordinary('/opt/meshstrata-node/meshstrata-agent','/srv/recovered/agent-000/config.json',accounts['node'],'restored-agent');node=cfg['control']['node_id'];lib.wait_for(lambda:r.http.api('GET','/api/v1/nodes/'+node)['control']=='online',45);lib.wait_for(lambda:r.current_observation(node),60);assert r.http.api('GET','/api/v1/routes/'+business['route']['id'])['published']==business['route'];r.fetch(business['url_drop'],status=(404,));raw,_,_=r.fetch(business['url_keep']);keep=json.loads((prior_dir/'full-keep.json').read_text());drop=json.loads((prior_dir/'full-drop.json').read_text());assert json.loads(raw)['proxies']==keep['proxies'];p_keep,req_keep=r.client(json.loads(raw));p_drop,req_drop=native_rejected(r,drop);req_keep();assert all(r.denied(req_drop)for _ in range(2));assert r.http.api('GET','/api/v1/subscriptions/'+business['drop'])['revoked_at'];proof['restore_admin_login_active_forwarding_revoked_denial']=True;proof['restored_processes']={k:processes(view,k)for k in('meshstrata-controller','meshstrata-agent','mihomo')}
  for role,expected in[('meshstrata-controller',h['roles']['controller']['sha256']),('meshstrata-agent','18e89436d9576c73edd49615532cd08f3fc3073028d28e3ee8a2b88606981e87'),('mihomo',lib.LOCKED_SHA)]:assert len(proof['restored_processes'][role])==1 and proof['restored_processes'][role][0]['sha256']==expected
  assert proof['restored_processes']['meshstrata-controller'][0]['uid']==roles['controller']['process']['uid'];assert proof['restored_processes']['meshstrata-agent'][0]['uid']==roles['node']['process']['uid'];proof['fixture_mount_view_path_fixed']=True;event('same_restored_Node_identity_current_observation_active_TCP_and_revoked_URL_identity_denied');result='pass';phase='complete'
 except BaseException as exc:failure=dict(first_step=phase,type=type(exc).__name__);lib.write(out/'private-traceback.txt',traceback.format_exc());lib.write(ROOT/'.local/core-egress-deploy-observation.json',dict(status='first_breakpoint',platform=a.platform,failure=failure,private_output=str(out)))
 finally:
  for role in('meshstrata-controller','meshstrata-agent'):
   for item in processes(view,role):
    with contextlib.suppress(ProcessLookupError):os.kill(item['pid'],signal.SIGTERM)
   with contextlib.suppress(Exception):wait(lambda:not processes(view,role),20)
  for proc in reversed(r.processes+restored):
   with contextlib.suppress(Exception):proc.stop()
  with contextlib.suppress(Exception):subprocess.run(view_command(inst,view,'/bin/su','-s','/bin/sh','-c','/opt/meshstrata-node/meshstrata-agent stop-runtime -config /srv/recovered/agent-000/config.json',accounts['node']),capture_output=True,timeout=45)
  for s in servers:
   with contextlib.suppress(Exception):s.shutdown();s.server_close()
  proof['own_source_processes_stopped']=not any(processes(inst.root,k)for k in('meshstrata-controller','meshstrata-agent','mihomo'));proof['own_restored_processes_stopped']=not any(processes(view,k)for k in('meshstrata-controller','meshstrata-agent','mihomo'));data=dict(result=result,failure=failure,phase=phase,proof=proof,events=events,seconds=round(time.monotonic()-started,6),private_output=str(out),resume_source=str(prior_dir));lib.write(out/'result.json',data);lib.write(run/(a.platform+'-resume1-result.json'),data);print(json.dumps(dict(result=result,failure=failure)))
 return 0 if result=='pass'else 1
if __name__=='__main__':raise SystemExit(main())
