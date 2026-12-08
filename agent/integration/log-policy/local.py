#!/usr/bin/env python3
"""Local production log-policy smoke; explicit role paths and fresh owned netns/state."""
import argparse,contextlib,hashlib,importlib.util,json,os,socket,subprocess,sys,time
from pathlib import Path
sys.dont_write_bytecode=True
ROOT=Path(__file__).resolve().parents[3]
spec=importlib.util.spec_from_file_location('logpolicy_ordinary',ROOT/'scripts/integration/i03c/local.py');lib=importlib.util.module_from_spec(spec);spec.loader.exec_module(lib)
def sha(p):
 with Path(p).open('rb')as f:return hashlib.file_digest(f,'sha256').hexdigest()
def main():
 p=argparse.ArgumentParser();p.add_argument('--controller',required=True,type=Path);p.add_argument('--agent',required=True,type=Path);p.add_argument('--ui-manifest',required=True,type=Path);p.add_argument('--run',required=True,type=Path);p.add_argument('--debug-seconds',type=int,default=12);a=p.parse_args();assert 8<=a.debug_seconds<=3600
 assert os.readlink('/proc/self/ns/net')!=os.readlink('/proc/1/ns/net');assert not a.run.exists();os.umask(0o077);a.run.mkdir(mode=0o700,parents=True)
 run=lib.Run(a.run.resolve(),a.controller.resolve(),a.agent.resolve(),ROOT/'.local/b16rc-delivery/meshstrata-b16-local-rc1/roles/node/mihomo');run.echo='127.0.0.1:19001'
 checks=[];proof={};started=time.monotonic();result='failed';agent=None
 def local():
  r=subprocess.run([str(a.agent),'healthcheck','-config',str(agent_cfg)],capture_output=True,timeout=10);assert r.returncode==0;return json.loads(r.stdout)['log_policy']
 def setting():return run.http.api('GET','/api/v1/settings/logs')
 def node():return run.http.api('GET',node_path)
 def mutation(rev):return dict(expected_revision=rev,idempotency_key=lib.ident('logop'))
 try:
  run.start_controller();ui=json.loads(a.ui_manifest.read_text())
  for name,digest in ui.items():
   raw,_,_=run.http.raw('GET','/'if name=='index.html'else'/'+name);assert hashlib.sha256(raw).hexdigest()==digest
  proof['served_ui_files']=len(ui);proof['served_index_sha256']=ui['index.html'];proof['controller_exe_sha256']=sha('/proc/%d/exe'%run.cp.p.pid)
  material=run.http.api('POST','/api/v1/nodes',dict(expected_revision=0,idempotency_key=lib.ident('issue'),name='Log policy smoke',connection_mode='direct',role='node',control_address='127.0.0.1',proxy_address='127.0.0.1'));run.passwords.append(material['token'])
  folder=a.run/'agent';folder.mkdir(mode=0o700);lib.write(folder/'ca.pem',material['ca_pem']);lib.write(folder/'token',material['token']);agent_cfg=folder/'agent.json'
  lib.write(agent_cfg,dict(state_dir=str(folder/'state'),log_level='error',control=dict(mode='control_only',controller_url=run.node_origin,ca_file=str(folder/'ca.pem'),ca_fingerprint=material['ca_fingerprint'],node_id=material['node_id'],token_file=str(folder/'token'))))
  run.cli(a.agent,'enroll',agent_cfg);agent=run.launch(a.agent,agent_cfg,'agent');node_path='/api/v1/nodes/'+material['node_id']+'/logs/policy';lib.wait_for(lambda:node()['state']=='confirmed',15)
  before=setting();assert not before['configured'] and before['controller']['report']['source']=='startup_config';assert local()['policy']['level']=='error'
  checks.append('normal HTTPS/admin/Origin/CSRF and enrolled Agent; unsaved DB defaults preserve startup baseline')
  policy=dict(level='info',file_bytes=512,files=2,total_bytes=1024,retention_seconds=60)
  body=dict(**mutation(before['revision']),policy=policy);saved=run.http.api('PUT','/api/v1/settings/logs',body);assert saved['controller']['state']=='confirmed';assert saved['policy']==policy
  lib.wait_for(lambda:node()['state']=='confirmed'and node()['actual']['revision']==saved['revision'],15);assert local()['policy']==policy
  replay=run.http.api('PUT','/api/v1/settings/logs',body);assert replay['replayed']and replay['revision']==saved['revision']
  # Real HTTP server diagnostics exercise Controller rotation without raw data.
  port=int(run.origin.rsplit(':',1)[1])
  for _ in range(30):
   with socket.create_connection(('127.0.0.1',port),timeout=2)as stream:stream.sendall(b'not-tls\n')
  # Agent startup/stopped records at the managed info level exercise the same
  # persisted stream across ordinary process restart, with identity unchanged.
  for i in range(4):
   agent.stop();agent=run.launch(a.agent,agent_cfg,'agent-restart-'+str(i));lib.wait_for(lambda:node()['state']=='confirmed',15)
  inventory={}
  for name,directory in [('controller',a.run/'controller/logs'),('agent',folder/'state/logs')]:
   files=list(directory.glob(name+'.*.log'));sizes=[f.stat().st_size for f in files];assert files and len(files)<=2 and max(sizes)<=512 and sum(sizes)<=1024,(name,sizes)
   inventory[name]=dict(files=len(files),bytes=sum(sizes),sizes=sizes)
  proof['real_limits']=inventory;checks.append('CAS/idempotence and real Controller/Agent bounded files; managed policy survives Agent restart')
  start=dict(**mutation(saved['revision']),duration_seconds=a.debug_seconds);debug=run.http.api('POST','/api/v1/settings/logs/debug',start);assert debug['controller']['report']['effective_level']=='debug'
  lib.wait_for(lambda:local()['effective_level']=='debug',5)
  again=run.http.api('POST','/api/v1/settings/logs/debug',start);assert again['debug_until']==debug['debug_until']and again['replayed']
  agent.stop();agent=run.launch(a.agent,agent_cfg,'agent-debug-restart');lib.wait_for(lambda:local()['debug_until']==debug['debug_until'],5)
  run.cp.stop();from datetime import datetime
  remaining=datetime.fromisoformat(debug['debug_until'].replace('Z','+00:00')).timestamp()-time.time();time.sleep(max(0,remaining)+.25);offline=local();assert offline['effective_level']=='info'and offline['debug_state']=='expired',offline
  proof['offline_actual']=offline;checks.append('bounded debug ID replay and same-boot restart keep original deadline; Agent locally expires with Controller stopped')
  run.cp=run.launch(a.controller,run.ccfg,'controller-restarted');lib.wait_for(lambda:run.http.api('GET','/readyz'));run.login();expired=setting();assert expired['debug_state']=='expired'and expired['controller']['report']['effective_level']=='info'
  lib.wait_for(lambda:node()['state']=='confirmed'and node()['actual']['effective_level']=='info',15)
  renewed=run.http.api('POST','/api/v1/settings/logs/debug',dict(**mutation(expired['revision']),duration_seconds=30));lib.wait_for(lambda:local()['effective_level']=='debug',5)
  stopped=run.http.api('DELETE','/api/v1/settings/logs/debug',mutation(renewed['revision']));assert stopped['debug_until']is None;lib.wait_for(lambda:local()['effective_level']=='info'and local()['debug_until']is None,5)
  proof['final_settings']=stopped;proof['final_node']=node();proof['agent_exe_sha256']=sha('/proc/%d/exe'%agent.p.pid)
  checks.append('Controller restart resumes persisted management base without extending expired debug; reconnect confirms actual; explicit stop restores base')
  result='passed'
 finally:
  run.close()
  out=dict(status=result,seconds=round(time.monotonic()-started,3),checks=checks,proof=proof,binaries={k:dict(path=str(getattr(a,k)),sha256=sha(getattr(a,k)))for k in ('controller','agent')},all_owned_processes_stopped=all(p.p.poll()is not None for p in run.processes),boundary='new own namespace and control_only Agent normal CLI/API; no installer/production/public T04/browser or Mihomo log-level changes')
  lib.write(a.run/'result.json',out);print(json.dumps(out,indent=2))
if __name__=='__main__':main()
