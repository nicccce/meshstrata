#!/usr/bin/env python3
"""Real HTTPS candidate, UI writes, read-only lifecycle audit, fixed native clients."""
import argparse,base64,contextlib,hashlib,importlib.util,json,os,socket,sqlite3,ssl,subprocess,sys,threading,time,traceback
from pathlib import Path
sys.dont_write_bytecode=True
from environment import ROOT,owned,target,command
spec=importlib.util.spec_from_file_location('journey',ROOT/'scripts/integration/i04journey/local.py');j=importlib.util.module_from_spec(spec);spec.loader.exec_module(j);lib=j.lib
PACKAGE=ROOT/'.local/i04-batch2-release/linux-amd64'
def service(run,name,action):return command(run,name,*(['systemctl',action,'meshstrata-node'] if name=='ubuntu' else ['rc-service','meshstrata-node',action]))
def stamp():return lib.stamp()
def rows(db,query,args=()):
 with sqlite3.connect('file:'+str(db)+'?mode=ro',uri=True) as c:
  c.row_factory=sqlite3.Row;c.execute('PRAGMA query_only=ON');return [dict(v)for v in c.execute(query,args)]
def audit(db):
 return dict(links=rows(db,'SELECT id,node_id,listener_id,state,cleanup_task_id FROM b06_internal_links'),
  ports=rows(db,'SELECT id,node_id,listener_id,address,transport,port,state,cleanup_confirmed_at FROM port_reservations'),
  publication_refs=rows(db,'SELECT operation_id,publication_id,link_id,released_at FROM b06_link_references'),
  entry_refs=rows(db,'SELECT identity_id,link_id,released_at FROM b06_entry_link_references'),
  intents=rows(db,'SELECT id,subscription_id,entry_key,identity_key,listener_id,state,revoked_at,cleanup_state,cleanup_task_id FROM b08_intents'),
  cleanup_receipts=rows(db,"SELECT t.id,t.subject_id,t.state,n.node_id,n.applied,n.cleanup_state,n.error_code,n.confirmed_at FROM tasks t JOIN task_nodes n ON n.task_id=t.id WHERE t.kind='cleanup'"))
def port_free(address,port,reuse=True):
 with socket.socket() as s:
  if reuse:s.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
  try:s.bind((address,port));return True
  except OSError:return False
def input_gate(envrun,out,data):
 folder=out/('consume-'+data['platform']);folder.mkdir(mode=0o700)
 virtual=envrun/'frozen-source/installer/node/release_consume_test.go'
 lib.write(folder/'overlay.json',dict(Replace={str(virtual):str(Path(__file__).with_name('input-consumer_test.go.in'))}))
 env=dict(os.environ,B09_INPUT_PATH=data['input_file'],GOCACHE=str(ROOT/'.local/cache/go'),GOTMPDIR=str(ROOT/'.local/cache/go-tmp'),GOMAXPROCS='2',CGO_ENABLED='0',GOPROXY='off',GOSUMDB='off')
 sources=sorted(str(f)for f in (virtual.parent).glob('*.go')if not f.name.endswith('_test.go'))
 argv=['flock',str(ROOT/'.local/cache/backend-check.lock'),'go','test','-mod=readonly','-p','2','-overlay',str(folder/'overlay.json'),*sources,str(virtual),'-run','^TestB09GeneratedInputConsumption$','-count=1']
 p=subprocess.run(argv,cwd=envrun/'frozen-source',env=env,capture_output=True,timeout=150);(folder/'gate.log').write_bytes(p.stdout+p.stderr)
 assert p.returncode==0,'frozen signed-source restricted input gate rejected'
 assert subprocess.run(['sh','-n',data['command_file']],capture_output=True).returncode==0
 import shlex
 argv=shlex.split(Path(data['command_file']).read_text());assert argv[argv.index('--installer-sha256')+1]=='303ebb4fe1fb38d236d0540c9f9da8bf2bf0a9515cbb6cc7e109beb741be3a3d'
 assert '--approve-local-policy'not in argv
 proof=dict(result='pass',at=stamp(),input_sha256=hashlib.sha256(Path(data['input_file']).read_bytes()).hexdigest(),copied_command_sha256=hashlib.sha256(Path(data['command_file']).read_bytes()).hexdigest(),frozen_signed_source_gate=True,source_digest='f871c6a30fe3ab1c1066434b50d85e925c143149b312339f5777d8f8fcbbdb09',scope='actual frozen readInput/setupInput/DecodeSetupJSON/Plan.Valid; no reinstall; command syntax and hash flags checked by browser')
 lib.write(folder/'result.json',proof);return proof

def rejected_client(run,config):
 cfg=json.loads(json.dumps(config));cfg['hosts']={'test.local':'127.0.0.1'};cfg['dns']['use-hosts']=True;cfg['tun']={'enable':False};cfg['mixed-port']=lib.port();cfg['bind-address']='127.0.0.1';cfg['dns']['listen']='127.0.0.1:%d'%lib.port()
 run.passwords.append(cfg['proxies'][0]['uuid']);folder=run.root/'revoked-native-client';folder.mkdir(mode=0o700);lib.write(folder/'config.json',cfg)
 assert subprocess.run([str(run.mihomo),'-t','-d',str(folder),'-f',str(folder/'config.json')],capture_output=True).returncode==0
 process=lib.Owned([run.mihomo,'-d',folder,'-f',folder/'config.json'],folder/'kernel.log');run.processes.append(process)
 def request():
  with socket.create_connection(('127.0.0.1',cfg['mixed-port']),timeout=3)as s:
   port=run.target.server_address[1];s.sendall(('GET http://127.0.0.1:%d/ HTTP/1.1\r\nHost: 127.0.0.1:%d\r\nConnection: close\r\n\r\n'%(port,port)).encode());result=b''
   while data:=s.recv(4096):
    result+=data
    if b'meshstrata-i03c-controlled-loopback'in result:return True
   raise AssertionError('revoked native request denied')
 lib.wait_for(lambda:port_open(cfg['mixed-port']),15);assert run.denied(request);return process,request
def port_open(port):
 try:
  with socket.create_connection(('127.0.0.1',port),timeout=.2):return True
 except OSError:return False

def main():
 p=argparse.ArgumentParser();p.add_argument('--run',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--resume-journey',type=Path);a=p.parse_args();envrun=owned(a.run);out=a.output.resolve();assert out.parent==envrun and not out.exists();os.umask(0o077);out.mkdir(mode=0o700);(out/'browser').mkdir()
 state=envrun/'state';previous=json.loads((state/'browser-input.json').read_text());pid,_=target(envrun,'ubuntu');assert os.readlink('/proc/self/ns/net')==os.readlink(f'/proc/{pid}/ns/net')
 marker=json.loads((ROOT/'.local/i04-batch2-ui-handoff.json').read_text());binary=Path(marker['controller_binary']);digest=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
 for path,key in [('controller_binary','controller_sha256'),('index_html','index_html_sha256'),('frontend_manifest','frontend_manifest_sha256'),('build_fingerprint','build_fingerprint_sha256')]:assert digest(Path(marker[path]))==marker[key]
 assert marker['controller_sha256']=='6c0d9f2a0224e869ac4c5c4b91e8804bfaf58542732267bd8ae76e9537d9f016'
 manifest=json.loads(Path(marker['frontend_manifest']).read_text());assert all(digest(Path(marker['frontend_dist'])/path)==value for path,value in manifest.items());lib.write(out/'candidate.json',marker)
 run=j.Journey(out,binary,PACKAGE/'meshstrata-agent',PACKAGE/'mihomo');run.origin=previous['origin'];run.node_origin=previous['node_origin'];run.password=previous['password'];run.passwords.append(run.password);run.ccfg=state/'controller.json';run.http=lib.HTTP(run.origin,state/'browser-tls/ca.pem')
 # Only native-client CA path; original managed control trust is preserved in copied state.
 (out/'controller-keys').mkdir();(out/'controller-keys/web-ca.pem').write_bytes((state/'browser-tls/ca.pem').read_bytes())
 db=state/'controller/controller.db';clients={};configs={};urls={};subscriptions={};native=[];gates={};browser=None;bp=None;phase='recovered_environment';failure=None;result='fail';start=time.monotonic();servers=[];initial=None
 try:
  run.target=lib.http.server.ThreadingHTTPServer(('127.0.0.1',0),lib.Target);echo=lib.TCP(('127.0.0.1',previous['canary_port']),lib.Echo);servers=[run.target,echo]
  ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.load_cert_chain(state/'tls-fixture/cert.pem',state/'tls-fixture/key.pem');run.reality=lib.TCP(('127.0.0.1',int(previous['reality_destination'].rsplit(':',1)[1])),lib.Reality);run.reality.context=ctx;servers.append(run.reality)
  for s in servers:threading.Thread(target=s.serve_forever,daemon=True).start()
  run.cp=run.launch(binary,run.ccfg,'final-controller');lib.wait_for(lambda:run.http.api('GET','/readyz'));run.login()
  for name in ('ubuntu','alpine'):
   subprocess.run(service(envrun,name,'start'),check=True,capture_output=True,timeout=40)
  index,_,_=run.http.raw('GET','/',authenticated=False);assert hashlib.sha256(index).hexdigest()==marker['index_html_sha256']
  versions={name:json.loads(subprocess.run([str(path),'version'],capture_output=True,check=True).stdout)for name,path in [('final_controller',binary),('frozen_agent',PACKAGE/'meshstrata-agent')]}
  # Verify running process inode for backend, not only file on disk.
  assert digest(Path(f'/proc/{run.cp.p.pid}/exe'))==marker['controller_sha256']
  for name in ('ubuntu','alpine'):
   assert digest(envrun/(name+'-root')/'opt/meshstrata-node/meshstrata-agent')==digest(PACKAGE/'meshstrata-agent')
   assert digest(envrun/(name+'-root')/'opt/meshstrata-node/mihomo')==digest(PACKAGE/'mihomo')
  initial=audit(db);lib.write(out/'audit-start.json',initial)
  run.record('final_candidate_running_executable_real_https_index_signed_package_and_recovered_installed_services_bound')
  metadata={**previous,**dict(output=str(out/'browser'),output_dir=str(out),web_cert_file=str(state/'browser-tls/web-cert.pem'),frontend_asset_sha256=manifest)};
  if a.resume_journey:
   assert a.resume_journey.resolve().parent==envrun;metadata['resume_journey']=str(a.resume_journey.resolve())
  lib.write(out/'browser-input.json',metadata)
  env=dict(os.environ,LD_LIBRARY_PATH=str(ROOT/'.local/browser-check/libs/usr/lib/x86_64-linux-gnu'),FONTCONFIG_FILE=str(ROOT/'.local/browser-check/fonts.conf'))
  with open(out/'browser.log','wb',buffering=0)as log:bp=subprocess.Popen(['node',str(Path(__file__).with_name('browser.mjs')),str(out/'browser-input.json')],stdout=log,stderr=log,env=env,start_new_session=True)
  def event(step,**extra):
   native.append(dict(step=step,at=stamp(),**extra));lib.write(out/'native-evidence.json',native);run.record(step)
  def download(name,status=200):
   anonymous=lib.HTTP(run.origin,state/'browser-tls/ca.pem');raw,headers,code=anonymous.raw('GET',urls[name].removeprefix(run.origin),status=(status,),authenticated=False)
   if status==200:
    assert headers['Cache-Control']=='no-store' and headers['Referrer-Policy']=='no-referrer'
    cfg=json.loads(raw);assert len(cfg['proxies'])==1 and cfg['tun']['enable'];configs[name]=cfg;lib.write(out/('full-'+name+'.json'),cfg)
    return dict(http_status=code,bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest(),ca_validated=True,anonymous=True)
   return dict(http_status=code,anonymous=True,ca_validated=True)
  def denied(name):
   return run.denied(clients[name][1])
  def cleanup_sub(name):
   v=run.http.api('GET','/api/v1/subscriptions/'+subscriptions[name]);assert v['revoked_at']
   return v if v['operations'] and all(op['cleanup']=='confirmed'for op in v['operations'])else None
  def repeated_denial(names):
   for _ in range(3):
    for name in names:assert denied(name),'revoked configuration unexpectedly forwarded'
  def stage(data):
   nonlocal initial
   step=data['step']
   if step=='frozen_input_gate':gates[data['platform']]=input_gate(envrun,out,data);event(step+'_'+data['platform']);return gates[data['platform']]
   if step in ('native_baseline','resume_baseline'):
    subscriptions.update(data['subscriptions'])
    for name in ('A','B'):
     urls[name]=(out/'browser'/('url-'+name+'.txt')).read_text();run.urls.append(urls[name]);
     if step=='resume_baseline' and name=='A':
      download(name,404);configs[name]=json.loads((a.resume_journey/'full-A.json').read_text());clients[name]=rejected_client(run,configs[name]);proof=dict(reused_successful_full_https_and_positive_native_evidence=str(a.resume_journey/'native-evidence.json'),current_download=404)
     else:proof=download(name);clients[name]=run.client(configs[name]);clients[name][1]()
     event((name+'_prior_positive_prefix_now_revoked_native_denial')if step=='resume_baseline'and name=='A'else(name+'_full_actual_copied_https_subscription_native_fixed_mihomo_expected_response'),download=proof)
    assert configs['A']['proxies'][0]['uuid']!=configs['B']['proxies'][0]['uuid'];assert configs['A']['proxies'][0]['port']!=configs['B']['proxies'][0]['port']
    baseline=audit(db);lib.write(out/'audit-baseline.json',baseline)
    identities={json.loads((out/'browser'/('sub-'+n+'.json')).read_text())['entries'][0]['identity_id']for n in ('A','B')}
    refs=[r for r in baseline['entry_refs']if r['identity_id']in identities and r['released_at']is None]
    assert len(refs)>=(1 if step=='resume_baseline' else 2) and len({r['link_id']for r in refs})==1,'subscriptions must share actual internal link'
    initial=baseline
    for r in baseline['ports']:
     if r['state']=='reserved':assert not port_free(r['address'],r['port']),'reserved listener must actually bind'
    event('recovered_B_active_A_revoked_same_original_shared_internal_link'if step=='resume_baseline'else'two_new_valid_distinct_entry_identities_and_ports_share_one_live_internal_link',active_entry_refs=len(refs))
   elif step.startswith('revoke_'):
    name=step[-1];download(name,404);v=lib.wait_for(lambda:cleanup_sub(name),90);lib.wait_for(lambda:denied(name),30);repeated_denial([name])
    snap=audit(db);lib.write(out/('audit-after-'+name+'.json'),snap)
    entry=json.loads((out/'browser'/('sub-'+name+'.json')).read_text())['entries'][0]
    diagnostics=[dict(address=r['address'],port=r['port'],state=r['state'],bind_without_reuse=port_free(r['address'],r['port'],False),bind_reusable=port_free(r['address'],r['port']))for r in snap['ports']]
    lib.write(out/('port-diagnostics-after-'+name+'.json'),dict(ports=diagnostics,proc_tcp=Path('/proc/net/tcp').read_text(),proc_tcp6=Path('/proc/net/tcp6').read_text()))
    intent=[r for r in snap['intents']if r['subscription_id']==subscriptions[name]];assert intent and all(r['cleanup_state']=='confirmed'for r in intent)
    port=[r for r in snap['ports']if r['listener_id']in {i['listener_id']for i in intent}];assert port and all(r['state']=='released' and r['cleanup_confirmed_at'] and port_free(r['address'],r['port'])for r in port)
    assert all(r['state']=='active'for r in snap['links']),'publication still holds last structural reference'
    for link in snap['links']:
     for r in snap['ports']:
      if r['listener_id']==link['listener_id']:assert r['state']=='reserved' and not port_free(r['address'],r['port'])
    if name=='A':proof=download('B');[clients['B'][1]()for _ in range(3)]
    else:proof=None;download('A',404);repeated_denial(['A','B'])
    event(name+'_revoke_download_404_three_native_requests_denied_entry_receipt_confirmed_port_released_other_reference_preserved',survivor_download=proof,operations=[{k:op.get(k)for k in ('entry_id','generation','state','cleanup','task_id','cleanup_task_id')}for op in v['operations']])
   elif step=='archive_last_reference':
    def complete():
     snap=audit(db);return snap if snap['links'] and all(r['state']=='released'and r['cleanup_task_id']for r in snap['links'])else None
    snap=lib.wait_for(complete,120);lib.write(out/'audit-after-archive.json',snap)
    assert all(r['released_at']for r in snap['publication_refs']+snap['entry_refs'])
    assert not rows(db,'SELECT * FROM b06_route_heads')
    for r in snap['ports']:assert r['state']=='released' and r['cleanup_confirmed_at'] and port_free(r['address'],r['port'])
    for link in snap['links']:
     receipts=[r for r in snap['cleanup_receipts']if r['id']==link['cleanup_task_id']];assert receipts and all(r['state']=='succeeded'and r['applied']==1 and r['cleanup_state']=='confirmed' and r['confirmed_at'] and r['error_code']is None for r in receipts)
    event('last_publication_reference_ui_archive_worker_receipts_confirmed_all_business_ports_released_and_bindable',released_ports=len(snap['ports']),internal_links=len(snap['links']))
   elif step=='restart_no_resurrection':
    for name in ('alpine','ubuntu'):subprocess.run(service(envrun,name,'stop'),capture_output=True,check=True,timeout=40)
    run.cp.stop();run.cp=run.launch(binary,run.ccfg,'final-controller-normal-restart');lib.wait_for(lambda:run.http.api('GET','/readyz'));run.login()
    for name in ('ubuntu','alpine'):subprocess.run(service(envrun,name,'start'),capture_output=True,check=True,timeout=40)
    # Wait for authenticated recovery/heartbeat; no synthetic DB rewrite or runtime ledger reset.
    oldnodes=[r['node_id']for r in initial['links']]+['node_98036e98a80daf34bb9f938019061e51']
    for key in set(oldnodes):lib.wait_for(lambda:run.http.api('GET','/api/v1/nodes/'+key)['control']=='online',45)
    for name in ('A','B'):download(name,404);assert cleanup_sub(name)
    repeated_denial(['A','B']);snap=audit(db);lib.write(out/'audit-after-restart.json',snap)
    assert all(r['state']=='released' and port_free(r['address'],r['port'])for r in snap['ports']);assert all(r['state']=='released'for r in snap['links'])
    assert not rows(db,'SELECT * FROM b06_route_heads');event('same_fixed_candidate_normal_restart_no_revoked_download_forwarding_or_port_resurrection',controller_executable_sha256=digest(Path(f'/proc/{run.cp.p.pid}/exe')))
   else:raise AssertionError('unknown own bridge step')
   return dict(result='pass')
  deadline=time.monotonic()+1100;seq=1
  while bp.poll()is None and time.monotonic()<deadline:
   request=out/'browser'/('request-'+str(seq)+'.json')
   if request.exists():
    data=json.loads(request.read_text());phase=data['step']
    try:proof=stage(data);lib.write(out/'browser'/('response-'+str(seq)+'.json'),proof)
    except Exception as exc:lib.write(out/'browser'/('response-'+str(seq)+'.json'),dict(result='fail',type=type(exc).__name__));raise
    seq+=1
   time.sleep(.15)
  assert bp.poll()is not None,'browser bounded budget expired';browser=json.loads((out/'browser/browser-result.json').read_text());assert bp.returncode==0,'real UI first breakpoint retained'
  run.evidence+=browser['checks'];result='pass'
 except Exception as exc:
  raw=traceback.format_exc()
  for secret in run.passwords+run.urls:
   if secret:raw=raw.replace(secret,'[redacted]')
  import re
  lib.write(out/'private-error.txt',re.sub(r'https?://[^\s\x22\x27<>]+','[URL redacted]',raw));failure=dict(first_step=phase,type=type(exc).__name__)
 finally:
  if bp and bp.poll()is None:
   try:bp.wait(6)
   except subprocess.TimeoutExpired:bp.terminate();bp.wait(10)
  if browser is None and(out/'browser/browser-result.json').exists():browser=json.loads((out/'browser/browser-result.json').read_text())
  for name in ('alpine','ubuntu'):
   with contextlib.suppress(Exception):subprocess.run(service(envrun,name,'stop'),capture_output=True,timeout=40)
  try:run.close()
  except Exception:result='fail';failure=dict(first_step='secret_log_scan')
  for s in servers:s.shutdown();s.server_close()
  secrets=run.passwords+run.urls+[u.rsplit('/',1)[-1]for u in run.urls];f=out/'browser/browser-secrets.json'
  if f.exists():secrets.extend(base64.b64decode(s).decode()for s in json.loads(f.read_text())['secrets_base64'])
  secrets+=list(getattr(run.http,'secrets',[]));patterns=[]
  for secret in secrets:
   if secret:
    b=secret.encode();patterns+=[b,base64.b64encode(b),b.hex().encode()]
  logs=list(out.rglob('*.log'));findings=[str(p.relative_to(out))for p in logs if any(s in p.read_bytes()for s in patterns)]
  if findings:result='fail';failure=dict(first_step='secret_log_scan')
  lib.write(out/'result.json',dict(result=result,failure=failure,browser=browser,native=native,input_gates=gates,checks=run.evidence,elapsed_seconds=round(time.monotonic()-start,3),recorded_at=stamp(),controller_sha256=marker['controller_sha256'],served_index_sha256=marker['index_html_sha256'],frontend_manifest_sha256=marker['frontend_manifest_sha256'],versions=locals().get('versions'),mihomo_version=subprocess.run([str(run.mihomo),'-v'],capture_output=True,check=True).stdout.decode().strip(),mihomo_sha256=digest(run.mihomo),actual_mode='TUN off, explicit HTTP mixed-port, client-only test.local hosts mapping; default full TUN config syntax checked',log_scan=dict(files=len(logs),patterns=len(patterns),findings=findings),own_processes_stopped=all(p.p.poll()is not None for p in run.processes),resume_prefix=str(a.resume_journey)if a.resume_journey else None,prior_reported_chain_controller_sha256='32ebcf93b89f61c06c341492480fdeb81086d2e522469b25a1ed8329f28274a0',external_T04='pending; user explicitly has no authorized cross-host targets for this round'))
  run.status(result)
 return 0 if result=='pass'else 1
if __name__=='__main__':raise SystemExit(main())
