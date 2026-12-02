#!/usr/bin/env python3
"""Signed Controller delta retest, fixed B16 Agent/Mihomo; require terminal failure before exit restore."""
import argparse,base64,contextlib,hashlib,importlib.util,json,os,secrets,socket,sqlite3,subprocess,sys,threading,time,traceback
from pathlib import Path
sys.dont_write_bytecode=True
from environment import ROOT,owned,budget
def module(name,path):
 s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
r03=module('egress_r03',ROOT/'scripts/integration/r03/local.py');lib=r03.lib
peer=module('egress_peer',ROOT/'scripts/integration/d07/peer.py')
RC=ROOT/'.local/b16rc-delivery/meshstrata-b16-local-rc1';PKG=RC/'roles/node'
CANDIDATE=ROOT/'.local/core-egress-release/controller-egress-recovery-v1'
CANDIDATE_KEY='d3c3ca788f1da85dfbf1c15eca6f136527c78a2ae948f076310464acfb1f0781'
CANDIDATE_ARCHIVE_SHA='79fdd6db07eac7d7c8283cea786605239dea3f5b84b028394addd4a480e352ee'
PINS=dict(controller='ec73363b491a4d4817489138148d147e4a5ca6ffad6de617d9e5168fca56d4d0',agent='18e89436d9576c73edd49615532cd08f3fc3073028d28e3ee8a2b88606981e87',mihomo='19cbe7ba1523a92ed2d0a30716ea093de57db05b7844db23de2b9c21fd7a1afa',key='9f76c35df648cd579e126ca5ec32bb39aeeb18c14d0c856258588b5c0e2e2678',verifier='01c71833067fc3e2953be82460600c0e3e01bedf81d81bde2ac7ee16a0bbbcf2')
def sha(p):
 with Path(p).open('rb')as f:return hashlib.file_digest(f,'sha256').hexdigest()
def append(p,data):
 with p.open('a')as f:f.write(json.dumps(data)+'\n');f.flush();os.fsync(f.fileno())
 p.chmod(0o600)
class CapturedHTTP(lib.HTTP):
 def __init__(self,*args):super().__init__(*args);self.secrets=set()
 def raw(self,method,path,data=None,*args,**kwargs):
  start=lib.stamp();append(self.journal,dict(event='request',at=start,method=method,path=path,data=data))
  v=super().raw(method,path,data,*args,**kwargs);self.secrets.update(c.value for c in self.jar)
  if self.csrf:self.secrets.add(self.csrf)
  append(self.journal,dict(event='response',started=start,at=lib.stamp(),status=v[2],body_base64=base64.b64encode(v[0]).decode()));return v
lib.HTTP=CapturedHTTP
class ExitHandler(r03.counted(lib.HTTPProxy)):
 def handle(self):
  if not self.server.enabled:
   with self.server.stats_lock:self.server.stats['outage_connections']+=1
   with contextlib.suppress(OSError):self.request.sendall(b'HTTP/1.1 503 Service Unavailable\r\nContent-Length: 0\r\nConnection: close\r\n\r\n')
   return
  super().handle()
class Target(lib.Target):
 def do_GET(self):
  with self.server.lock:self.server.hits+=1
  super().do_GET()
class Run(r03.Run):
 def launch(self,binary,cfg,label):
  data=json.loads(Path(cfg).read_text());data['log_level']='info';lib.write(cfg,data)
  return super().launch(binary,cfg,label)
 def start_controller(self):
  super().start_controller();lib.write(self.root/'private-session.json',dict(password=self.password,origin=self.origin,node_origin=self.node_origin))
 def delete_once(self,key):
  v=self.http.api('GET','/api/v1/subscriptions/'+key);body=dict(expected_revision=v['revision'],idempotency_key=lib.ident('delete'))
  lib.write(self.root/('delete-'+key+'.json'),body);return self.http.api('DELETE','/api/v1/subscriptions/'+key,body)
def rows(db,table,columns):
 with sqlite3.connect('file:'+str(db)+'?mode=ro',uri=True)as c:
  c.row_factory=sqlite3.Row;c.execute('PRAGMA query_only=ON');available={r[1]for r in c.execute('PRAGMA table_info('+table+')')};fields=[x for x in columns.split(',')if x in available];return [dict(v)for v in c.execute('SELECT '+','.join(fields)+' FROM '+table)]
def audit(db):
 return dict(intents=rows(db,'b08_intents','id,subscription_id,entry_key,identity_key,listener_id,state,revoked_at,cleanup_state,cleanup_task_id,cleanup_id,cleanup_generation,generation,dispatch_epoch,cleanup_epoch,reference_released_at'),
 links=rows(db,'b06_internal_links','id,node_id,listener_id,state,cleanup_task_id'),
 ports=rows(db,'port_reservations','id,node_id,listener_id,address,transport,port,state,cleanup_confirmed_at'),
 publication_refs=rows(db,'b06_link_references','operation_id,publication_id,link_id,released_at'),entry_refs=rows(db,'b06_entry_link_references','identity_id,link_id,released_at'),node_state=rows(db,'b04_node_state','node_id,applied_revision,artifact_digest,effective_digest,epoch,evidence_at,evidence_task_id,evidence_sequence,reconciliation'),grants=rows(db,'b04_grants','identity_id,entry_id,listener_id,node_id,generation,grant_digest,origin_task_id,restricted_at,confirmed_at'),restriction_results=rows(db,'b04_results','task_id,node_id,sequence,received_at,applied,verification,rollback_state,cleanup_state,error_code,confirmed_at'),target_phases=rows(db,'b04_targets','task_id,node_id,phase,fetched'))
def safe_sub(v):
 return {k:v.get(k)for k in('id','revision','revoked_at','sync')}|dict(entries=[{k:e.get(k)for k in('id','identity_id','generation','port','revoked_at','cleanup','sync')}for e in v['entries']],operations=[{k:o.get(k)for k in('id','entry_id','identity_id','generation','state','cleanup','task_id','cleanup_task_id')}for o in v['operations']])
def stable_sub(v):
 return {k:v.get(k)for k in('id','revision','revoked_at')}|dict(entries=[{k:e.get(k)for k in('id','identity_id','generation','port','revoked_at')}for e in v['entries']],install_tasks=[o.get('task_id')for o in v['operations']])
def safe_task(v):
 return {k:v.get(k)for k in('id','kind','state','created_at','deadline','subject')}|dict(nodes=[{k:n.get(k)for k in('node_id','target_revision','target_digest','applied','verification','rollback','cleanup','confirmed_at')}|dict(issue={k:n['issue'].get(k)for k in('code','stage')}if n.get('issue')else None)for n in v['nodes']])
def open_port(port):
 try:
  with socket.create_connection(('127.0.0.1',port),timeout=.25):return True
 except OSError:return False
def free_port(address,port):
 with socket.socket()as s:
  s.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
  try:s.bind((address,port));return True
  except OSError:return False
def identity(p):
 d=peer.identity(p.p.pid);assert d.get('start')==p.start and d.get('state')not in('Z','X')
 return {k:d[k]for k in('pid','start','argv_sha256','exe_inode','exe_device')}|dict(exe_sha256=sha(Path('/proc')/str(p.p.pid)/'exe'))

def verify_candidate():
 h=json.loads((ROOT/'.local/core-egress-recovery-handoff.json').read_text());c=h['new_candidate'];assert Path(c['directory'])==CANDIDATE;assert c['controller_sha256']==PINS['controller']and c['public_key_sha256']==CANDIDATE_KEY and c['archive_sha256']==CANDIDATE_ARCHIVE_SHA
 for p,v in[(Path(c['archive']),CANDIDATE_ARCHIVE_SHA),(CANDIDATE/'review-key.pub',CANDIDATE_KEY),(CANDIDATE/'manifest.json',c['manifest_sha256']),(CANDIDATE/'SHA256SUMS',c['sums_sha256'])]:assert sha(p)==v
 sig=subprocess.run(['openssl','pkeyutl','-verify','-rawin','-pubin','-inkey',str(CANDIDATE/'review-key.pub'),'-in',str(CANDIDATE/'SHA256SUMS'),'-sigfile',str(CANDIDATE/'SHA256SUMS.sig')],capture_output=True,timeout=20);assert sig.returncode==0
 subprocess.run(['sha256sum','--check','--quiet','SHA256SUMS'],cwd=CANDIDATE,capture_output=True,check=True,timeout=30)
 return dict(archive_sha256=CANDIDATE_ARCHIVE_SHA,controller_sha256=PINS['controller'],independent_key_sha256=CANDIDATE_KEY,manifest_sha256=c['manifest_sha256'],sums_sha256=c['sums_sha256'],signature_verified=True,files_verified=True,trust_source='independently pinned handoff review key; local test candidate, not production release',manifest=json.loads((CANDIDATE/'manifest.json').read_text()))
def read_old_receipt(db,task):
 with sqlite3.connect('file:'+str(db)+'?mode=ro',uri=True)as c:
  c.row_factory=sqlite3.Row;c.execute('PRAGMA query_only=ON');result=[dict(x)for x in c.execute('SELECT t.id,t.state,n.node_id,n.applied,n.verification,n.rollback_state,n.cleanup_state,n.error_code,n.result_sequence FROM tasks t JOIN task_nodes n ON n.task_id=t.id WHERE t.id=?',(task,))]
 assert result and any(x['state']=='failed'and x['applied']==1 and x['verification']=='failed'and x['rollback_state']=='failed'and x['cleanup_state']=='pending'and x['error_code']=='RELEASE_FAILED'for x in result);return result
def all_ports_released(db):
 snapshot=audit(db)
 if not snapshot['links']or any(x['state']!='released'for x in snapshot['links']):return None
 if any(x['released_at']is None for x in snapshot['publication_refs']+snapshot['entry_refs']):return None
 if any(x['state']!='released'or not x['cleanup_confirmed_at']or not free_port(x['address'],x['port'])for x in snapshot['ports']):return None
 with sqlite3.connect('file:'+str(db)+'?mode=ro',uri=True)as c:
  c.row_factory=sqlite3.Row;c.execute('PRAGMA query_only=ON');snapshot['cleanup_receipts']=[dict(x)for x in c.execute("SELECT t.id,t.state,n.node_id,n.applied,n.verification,n.cleanup_state,n.error_code,n.confirmed_at FROM tasks t JOIN task_nodes n ON n.task_id=t.id WHERE t.kind='cleanup'")]
 for link in snapshot['links']:
  rs=[x for x in snapshot['cleanup_receipts']if x['id']==link['cleanup_task_id']]
  if not rs or any(x['state']!='succeeded'or x['applied']!=1 or x['cleanup_state']!='confirmed'or x['error_code']is not None or not x['confirmed_at']for x in rs):return None
 return snapshot

def main():
 p=argparse.ArgumentParser();p.add_argument('run',type=Path);p.add_argument('--name',required=True);p.add_argument('--mode',choices=['closed','reject'],required=True);p.add_argument('--down-budget',type=int,default=90);a=p.parse_args();assert a.name.isalnum()and 3<=a.down_budget<=120;run,ram=owned(a.run);budget(run);out=ram/a.name;assert not out.exists();out.mkdir(mode=0o700);os.umask(0o077);CapturedHTTP.journal=out/'http-private.jsonl';r=Run(out,CANDIDATE/'meshstrata-controller',PKG/'meshstrata-agent',PKG/'mihomo');servers=[];proof={};events=[];phase='signed_roles';result='fail';failure=None;started=time.monotonic();db=out/'controller/controller.db'
 def event(step,**data):
  row=dict(step=step,at=lib.stamp(),seconds=round(time.monotonic()-started,6),**data);events.append(row);lib.write(out/'events.json',events);print(step,flush=True)
 def publish_observation(state,**data):
  value=dict(status=state,candidate='controller-egress-recovery-v1+B16-Agent-Mihomo',pins=PINS,case=a.name,mode=a.mode,phase=phase,private_result=str(out/'result.json'),timestamp=lib.stamp(),**data);lib.write(run/(a.name+'-observation.json'),value);public=ROOT/'.local/core-egress-recovery-retest-observation.json'
  previous=json.loads(public.read_text())if public.exists()else{}
  if previous.get('first_failure_preserved')and previous.get('case')!=a.name:return
  lib.write(public,value)
 try:
  for k,b in [('controller',r.controller),('agent',r.agent),('mihomo',r.mihomo),('key',RC/'review-key.pub'),('verifier',RC/'meshstrata-rc')]:assert sha(b)==PINS[k]
  proof['candidate_signature']=verify_candidate()
  verify=subprocess.run(['sh',str(RC/'rc.sh'),'--trust-key',str(RC/'review-key.pub'),'--trust-key-sha256',PINS['key'],'--verifier-sha256',PINS['verifier'],'verify'],capture_output=True,timeout=120);assert verify.returncode==0;proof['signature']=json.loads(verify.stdout);proof['versions']={k:subprocess.run([str(b),'-v'if k=='mihomo'else'version'],capture_output=True,check=True,timeout=15).stdout.decode().strip()for k,b in [('controller',r.controller),('agent',r.agent),('mihomo',r.mihomo)]}
  phase='normal_two_node_shared_route';r.target=lib.http.server.ThreadingHTTPServer(('127.0.0.1',0),Target);r.target.lock=threading.Lock();r.target.hits=0;echo=lib.TCP(('127.0.0.1',0),lib.Echo);r.echo='127.0.0.1:'+str(echo.server_address[1]);proxy=lib.TCP(('127.0.0.1',0),ExitHandler);proxy.username='owned';proxy.password=secrets.token_urlsafe(24);proxy.canary=r.echo;proxy.target_port=r.target.server_address[1];proxy.stats=dict(accepted=0,rejected=0,outage_connections=0);proxy.stats_lock=threading.Lock();proxy.enabled=True;r.proxies={'http':proxy};r.passwords.append(proxy.password);servers=[r.target,echo,proxy]
  for s in servers:threading.Thread(target=s.serve_forever,daemon=True).start()
  r.start_controller();r.business_materials();servers.append(r.reality);n=r.node(('ss2022',));ingress=r.node(('ss2022',));profile=r.profile('Owned egress recovery MATCH')
  target=dict(node_id=n['id'],type='http',interface='',host='127.0.0.1',dial_ip='127.0.0.1',port=proxy.server_address[1]);pin=r.http.api('POST','/api/v1/egress-targets',dict(expected_revision=0,idempotency_key=lib.ident('target'),name='Owned recovery HTTP',target=target))['pin'];pin=r.http.api('POST','/api/v1/egress-targets/'+pin['id']+'/credentials',dict(expected_revision=pin['revision'],idempotency_key=lib.ident('auth'),pin=pin,username=proxy.username,password=proxy.password))['pin'];deadline=r.validate(pin);lib.wait_for(lambda:r.http.api('GET','/api/v1/egress-targets/'+pin['id']).get('observation',{}).get('current'),max(0,deadline-time.monotonic()));policy=r.http.api('POST','/api/v1/egress-policies',dict(expected_revision=0,idempotency_key=lib.ident('policy'),name='Owned recovery',node_id=n['id'],dns=n['dns']['pin'],targets=[pin],rules=[dict(destination='MATCH',target=pin,no_resolve=False)]))['pin'];route=r.route([ingress,n],policy=policy)
  A,urlA,cfgA=r.subscribe(route,profile,expiry=3600);B,urlB,cfgB=r.subscribe(route,profile,expiry=3600);pa,ra=r.client(cfgA);pb,rb=r.client(cfgB);ra();rb();lib.write(out/'full-A.json',cfgA);lib.write(out/'full-B.json',cfgB)
  assert A['entries'][0]['identity_id']!=B['entries'][0]['identity_id']and cfgA['proxies'][0]['port']!=cfgB['proxies'][0]['port'];baseline=audit(db);lib.write(out/'baseline.json',baseline);ids={A['entries'][0]['identity_id'],B['entries'][0]['identity_id']};refs=[x for x in baseline['entry_refs']if x['identity_id']in ids and x['released_at']is None];shared={x['link_id']for x in refs};proof['shared_internal_links']=len(shared);proof['shared_internal_reference_count']=len(refs)
  assert len(shared)==1 and len(refs)==2,'two independent entries must share one real internal link'
  proof['route_hops']=2;proof['baseline_subscription_B']=stable_sub(B);proof['baseline_subscription_A']=safe_sub(A);proof['actual_processes_before_outage']=dict(controller=identity(r.cp),exit_agent=identity(n['process']),ingress_agent=identity(ingress['process']));kernel_before=peer.owned_expected(Path(n['cfg']['state_dir']),r.mihomo);proof['kernel_before']=kernel_before;proof['full_configuration_sha256']={k:sha(out/('full-'+k+'.json'))for k in('A','B')};event('same_two_hop_route_two_valid_distinct_downloads_and_real_native_clients',internal_links=len(shared))
  # Refresh only while healthy; thereafter do not submit any retry/DELETE or rotate intent.
  deadline=r.validate(pin);fresh=lib.wait_for(lambda:r.http.api('GET','/api/v1/egress-targets/'+pin['id']).get('observation',{}).get('current'),max(0,deadline-time.monotonic()));lib.write(out/'last-healthy-egress.json',r.http.api('GET','/api/v1/egress-targets/'+pin['id']))
  phase='exit_down_single_delete';address=proxy.server_address;auth_hash=json.dumps([address,proxy.username,proxy.password]).encode();proof['exit_binding_sha256']=hashlib.sha256(auth_hash).hexdigest();attrs={k:getattr(proxy,k)for k in('username','password','canary','target_port','stats','stats_lock')};down=time.monotonic();proof['exit_stopped_at']=lib.stamp()
  if a.mode=='closed':proxy.shutdown();proxy.server_close()
  else:proxy.enabled=False
  current=r.http.api('GET','/api/v1/subscriptions/'+A['id']);body=dict(expected_revision=current['revision'],idempotency_key=lib.ident('delete'));lib.write(out/'original-delete-input.json',body);deleted=time.monotonic();proof['single_delete_at']=lib.stamp();proof['outage_to_delete_seconds']=deleted-down;r.http.api('DELETE','/api/v1/subscriptions/'+A['id'],body);proof['A_DELETE_count_before_teardown']=1;r.fetch(urlA,status=(404,));r.http.raw('POST','/api/v1/subscriptions/'+A['id']+'/download-link',status=(404,));proof['download_revoked_during_outage']=True;assert r.denied(rb),'exit not actually unavailable';event('exit_unavailable_A_revoked_download_denied_B_business_fails_without_exit')
  first=None;last=None;old_tasks={};terminal=None;seen_applied=False
  def sample(label):
   nonlocal first,last,seen_applied,terminal
   sub=r.http.api('GET','/api/v1/subscriptions/'+A['id']);task_ids=set(old_tasks)|{o['cleanup_task_id']for o in sub['operations']if o.get('cleanup_task_id')};tasks={key:safe_task(r.http.api('GET','/api/v1/tasks/'+key))for key in task_ids};old_tasks.update(tasks)
   for t in tasks.values():
    for x in t['nodes']:
     if x['applied']and x['verification']=='failed'and x['cleanup']=='pending':seen_applied=True
     if x['applied']and x['verification']=='failed'and x['cleanup']=='pending'and(x.get('issue')or{}).get('code')=='RELEASE_FAILED'and t['state']in('failed','rollback_failed','timed_out','cancelled'):terminal=t['id']
   snapshot=audit(db);row=dict(stage=label,at=lib.stamp(),since_delete=round(time.monotonic()-deleted,6),subscription=safe_sub(sub),tasks=tasks,A_entry_tcp_open=open_port(cfgA['proxies'][0]['port']),B_entry_tcp_open=open_port(cfgB['proxies'][0]['port']),audit=snapshot);append(out/'timeline.jsonl',row)
   if first is None:first=row
   last=row;return sub,tasks,row
  end=deleted+a.down_budget
  while time.monotonic()<end:
   sub,tasks,row=sample('exit-down')
   # Keep the controlled outage for the requested window even after a terminal receipt.
   time.sleep(1)
  proof['old_task_applied_verification_failed_seen']=seen_applied;proof['old_terminal_RELEASE_FAILED_task']=terminal;proof['down_observation_seconds']=round(time.monotonic()-deleted,6);proof['last_down_sample']=last;proof['entry_denial_independent_of_exit_during_outage']=not last['A_entry_tcp_open']and last['B_entry_tcp_open'];event('outage_branch_observed',applied_failed=seen_applied,terminal_RELEASE_FAILED=bool(terminal),cleanup_task_count=len(old_tasks),A_entry_tcp_open=last['A_entry_tcp_open'])
  phase='required_terminal_failure_precondition';assert terminal is not None,'required Applied/RELEASE_FAILED terminal branch not reached';receipt=old_tasks[terminal];assert any(x['applied']and x['verification']=='failed'and x['rollback']=='failed'and x['cleanup']=='pending'and(x.get('issue')or{}).get('code')=='RELEASE_FAILED'for x in receipt['nodes']);persistent=read_old_receipt(db,terminal);lib.write(out/'terminal-failure-before-restore.json',dict(at=lib.stamp(),task=receipt,persistent=persistent));proof['required_terminal_precondition_saved']=True;proof['original_failed_task_id']=terminal
  phase='restore_only_exit_same_processes';assert identity(r.cp)==proof['actual_processes_before_outage']['controller']and identity(n['process'])==proof['actual_processes_before_outage']['exit_agent']and identity(ingress['process'])==proof['actual_processes_before_outage']['ingress_agent'];before_restore_intents=audit(db)['intents'];lib.write(out/'before-restore-intents.json',before_restore_intents)
  if a.mode=='closed':
   proxy=lib.TCP(address,ExitHandler)
   for k,v in attrs.items():setattr(proxy,k,v)
   proxy.enabled=True;r.proxies['http']=proxy;servers.append(proxy);threading.Thread(target=proxy.serve_forever,daemon=True).start()
  else:proxy.enabled=True
  restored=time.monotonic();proof['exit_restored_at']=lib.stamp();assert hashlib.sha256(json.dumps([proxy.server_address,proxy.username,proxy.password]).encode()).hexdigest()==proof['exit_binding_sha256']
  with socket.create_connection(address,timeout=3)as s:
   s.settimeout(3);auth=base64.b64encode((proxy.username+':'+proxy.password).encode());s.sendall(b'CONNECT '+r.echo.encode()+b' HTTP/1.1\r\nProxy-Authorization: Basic '+auth+b'\r\n\r\n');head=b''
   while b'\r\n\r\n'not in head:
    b=s.recv(1);assert b;head+=b
   assert head.startswith(b'HTTP/1.1 200 ');payload=os.urandom(32);s.sendall(payload);got=b''
   while len(got)<len(payload):
    b=s.recv(32-len(got));assert b;got+=b
   assert got==payload
  proof['restored_authenticated_echo']=True;recovered=None
  while time.monotonic()-restored<90:
   sub,tasks,row=sample('restore-observe-only')
   if sub['operations']and all(o['cleanup']=='confirmed'for o in sub['operations']):recovered=sub;break
   time.sleep(1)
  proof['restoration_to_last_sample_seconds']=round(time.monotonic()-restored,6);proof['cleanup_confirmed_without_process_restart_or_new_DELETE']=recovered is not None;proof['actual_processes_after_restore']=dict(controller=identity(r.cp),exit_agent=identity(n['process']),ingress_agent=identity(ingress['process']));assert proof['actual_processes_after_restore']==proof['actual_processes_before_outage'];proof['same_controller_agent_processes']=True
  # Surviving traffic distinguishes authorization from outage failure after restore.
  phase='independent_authorization_and_reference_checks';lib.wait_for(rb,20);proof['B_real_forwarding_after_restore']=True;proof['A_real_forwarding_denied_after_restore']=all(r.denied(ra)for _ in range(3));assert proof['A_real_forwarding_denied_after_restore'];afterB=r.http.api('GET','/api/v1/subscriptions/'+B['id']);assert stable_sub(afterB)==proof['baseline_subscription_B'];proof['B_identity_generation_port_install_task_unchanged']=True;r.fetch(urlA,status=(404,));r.fetch(urlB,status=(200,));final=audit(db);lib.write(out/'after-restore.json',final);proof['shared_reference_after_restore']=final;live_links=[x for x in final['links']if x['id']in shared];assert len(live_links)==1 and all(x['state']=='active'for x in live_links);assert any(x['identity_id']==B['entries'][0]['identity_id']and x['link_id']in shared and x['released_at']is None for x in final['entry_refs']);assert any(x['link_id']in shared and x['released_at']is None for x in final['publication_refs']);link_listeners={x['listener_id']for x in live_links};assert all(x['state']=='reserved'and not free_port(x['address'],x['port'])for x in final['ports']if x['listener_id']in link_listeners);proof['shared_link_publication_and_B_refs_preserved_bound']=True
  original={x['id']:x for x in before_restore_intents if x['subscription_id']==A['id']};now={x['id']:x for x in final['intents']if x['subscription_id']==A['id']};assert original.keys()==now.keys()
  for key in original:
   for field in('id','subscription_id','entry_key','identity_key','listener_id','revoked_at','cleanup_id','generation'):assert original[key].get(field)==now[key].get(field),'logical original revocation changed'
  proof['same_persisted_delete_intent']=True;original_grant=next(x for x in baseline['grants']if x['identity_id']==A['entries'][0]['identity_id']);current_grant=next(x for x in final['grants']if x['identity_id']==original_grant['identity_id']);grant_fields=('identity_id','entry_id','listener_id','node_id','generation','grant_digest','origin_task_id');assert all(original_grant[k]==current_grant[k]for k in grant_fields),'grant Origin or credential binding changed';proof['grant_origin_and_credential_binding_unchanged']=True;proof['original_grant_binding']={k:original_grant[k]for k in grant_fields}
  A_listeners={x['listener_id']for x in now.values()};A_ports=[x for x in final['ports']if x['listener_id']in A_listeners];proof['A_ports']=[dict(**x,actually_bindable=free_port(x['address'],x['port']))for x in A_ports];proof['A_ports_released']=bool(A_ports)and all(x['state']=='released'and x['cleanup_confirmed_at']and free_port(x['address'],x['port'])for x in A_ports);proof['B_listener_still_bound']=open_port(cfgB['proxies'][0]['port']);assert proof['B_listener_still_bound']
  if recovered is None:
   result='product_breakpoint_delta_same_intent_not_confirmed_within_90s';failure=dict(first_step='restore_only_exit_same_processes',type='CleanupDidNotConverge');publish_observation(result,old_terminal_RELEASE_FAILED_task=terminal,applied_failed_seen=seen_applied,last_cleanup=[o['cleanup']for o in last['subscription']['operations']],reproduction='signed controller-egress-recovery-v1 + fixed B16 Agent/Mihomo; one HTTP exit outage, one original DELETE, restore exact exit only, observe90s; no service restart or DELETE replay')
  else:
   assert proof['A_ports_released'];result='pass_terminal_failed_task_branch'if terminal else'pass_pending_branch_terminal_failed_task_prerequisite_not_reached';event('original_delete_converged_other_identity_valid_entry_port_released',branch=result);publish_observation(result,old_terminal_RELEASE_FAILED_task=terminal,applied_failed_seen=seen_applied,qualified=not bool(terminal))
  # Product cleanup is a separate stage, after all observations, never an A retry.
  phase='separate_owned_resource_teardown';pa.stop();pb.stop();r.delete_once(B['id']);lib.wait_for(lambda:all(o['cleanup']=='confirmed'for o in r.http.api('GET','/api/v1/subscriptions/'+B['id'])['operations']),90)
  if recovered is not None:
   current=r.http.api('GET','/api/v1/routes/'+route['id']);r.http.api('DELETE','/api/v1/routes/'+route['id'],dict(expected_revision=current['pin']['revision'],idempotency_key=lib.ident('archive')));event('separate_B_revoke_and_route_archive_after_observation');phase='last_reference_worker_confirmation_and_rebind';released=lib.wait_for(lambda:all_ports_released(db),120);lib.write(out/'after-last-reference.json',released);proof['all_last_references_released_and_ports_rebindable']=True;proof['last_reference_snapshot']=released;event('last_references_all_real_cleanup_receipts_confirmed_and_ports_bindable')
 except BaseException as exc:
  failure=dict(first_step=phase,type=type(exc).__name__);lib.write(out/'private-traceback.txt',traceback.format_exc());publish_observation('first_breakpoint',failure=failure,prior_branch_result=result);result='fail'if not result.startswith('product_breakpoint')else result
 finally:
  try:r.close();proof['own_product_processes_stopped']=all(x.p.poll()is not None for x in r.processes)
  except BaseException as exc:proof['cleanup_error']=type(exc).__name__;lib.write(out/'cleanup-private.txt',traceback.format_exc())
  for s in servers:
   with contextlib.suppress(Exception):s.shutdown();s.server_close()
  lib.write(out/'result.json',dict(result=result,failure=failure,phase=phase,proof=proof,events=events,pins=PINS,mode=a.mode,private_output=str(out),seconds=round(time.monotonic()-started,6),budget=budget(run)));lib.write(run/(a.name+'-result.json'),json.loads((out/'result.json').read_text()));print(json.dumps(dict(result=result,failure=failure)))
 return 0 if result.startswith('pass_')else 1
if __name__=='__main__':raise SystemExit(main())
