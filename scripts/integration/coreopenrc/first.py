#!/usr/bin/env python3
"""Fresh Alpine BOTH first execution and documented UI/input continuation only."""
import pathlib,sys,json,os,ssl,secrets,subprocess,threading,time,traceback,contextlib,re,hashlib,signal,shutil
sys.dont_write_bytecode=True
import complete as c
from prefix import old
from first_support import Instance
from environment import command
run,ram=c.owned(pathlib.Path(sys.argv[1]));case=sys.argv[2];out=ram/sys.argv[3];assert out.parent==ram and not out.exists();os.umask(0o077);out.mkdir(mode=0o700);inst=Instance(run,case,out);h=json.loads((run/(case+'-handoff.json')).read_text());start=time.monotonic();phase='independent_pins_and_clean_root';events=[];proof={};failure=None;result='fail';browser=None;servers=[];stop=threading.Event();budget_abort=threading.Event();active=None;sampler=None;http=None;cache={};first_start=None;password=secrets.token_urlsafe(24);inst.secrets.append(password)
def free(path):
 v=os.statvfs(path);return v.f_bavail*v.f_frsize
def event(label,**data):
 row=dict(step=label,at=c.lib.stamp(),seconds=round(time.monotonic()-start,6),**data);events.append(row);c.lib.write(out/'events.json',events);print(json.dumps(dict(step=label,exit=data.get('exit'),duration=data.get('duration'))),flush=True)
def snapshot():
 live=pathlib.Path('/proc')/str(inst.pid)/'root';row=dict(at=c.lib.stamp(),phase=phase,root_free=free(c.ROOT),tmp_free=free(ram),roles={})
 for role in('meshstrata-controller','meshstrata-agent','mihomo'):row['roles'][role]=[]
 for path in pathlib.Path('/proc').iterdir():
  if not path.name.isdigit():continue
  try:
   if pathlib.Path(os.readlink(path/'root'))!=inst.root:continue
   role=pathlib.Path(os.readlink(path/'exe')).name
   if role not in row['roles']:continue
   stat_fields=(path/'stat').read_text().rsplit(')',1)[1].split();key=(int(path.name),stat_fields[19])
   if key not in cache:
    status={x.split(':',1)[0]:x.split(':',1)[1].strip()for x in(path/'status').read_text().splitlines()if ':'in x};cache[key]=dict(pid=int(path.name),start=stat_fields[19],uid=int(status['Uid'].split()[0]),ppid=int(status['PPid']),sha256=c.sha(path/'exe'))
   row['roles'][role].append(cache[key])
  except (OSError,ValueError):pass
 row['run_state']={}
 for unit in('meshstrata-controller','meshstrata-node'):
  p=live/'run'/(unit+'.pid');row['run_state'][unit]=dict(pidfile=p.read_text().strip()if p.exists()else None,flags=[name for name in('started','starting','stopping','inactive')if(live/'run/openrc'/name/unit).exists()])
 if http:
  try:row['HTTPS']=http.raw('GET','/readyz',status=(200,503),authenticated=False)[2]
  except Exception as e:row['HTTPS_error']=type(e).__name__
 return row
def sample():
 while not stop.is_set():
  try:
   row=snapshot()
   with(out/'timeline.jsonl').open('a')as f:f.write(json.dumps(row)+'\n')
   if row['root_free']<64<<20 or row['tmp_free']<128<<20:
    budget_abort.set()
    if active is not None and active.poll()is None:
     with contextlib.suppress(ProcessLookupError):os.killpg(active.pid,signal.SIGTERM)
  except Exception as e:
   with(out/'sampler-errors.jsonl').open('a')as f:f.write(json.dumps(dict(type=type(e).__name__,at=c.lib.stamp()))+'\n')
  stop.wait(.4)
def invoke(key,values=None,expected=0,extra=(),stdin=None,label=None):
 global active,first_start
 assert free(c.ROOT)>=64<<20 and free(ram)>=148<<20,'safe resource reserve unavailable';assert not budget_abort.is_set(),'resource budget stopped own command';name=label or key;argv=c.mapped(h,key,values)+list(extra)
 assert not any(s and any(s in str(a)for a in argv)for s in inst.secrets),'credential in argument';began=time.monotonic()
 if key=='install_both_first':first_start=began
 c.lib.write(out/(name+'-argv.json'),argv);active=inst.popen(argv,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
 try:stdout,stderr=active.communicate(stdin,timeout=180)
 except subprocess.TimeoutExpired:
  os.killpg(active.pid,signal.SIGTERM);stdout,stderr=active.communicate(timeout=15);raise
 finally:
  if active.poll()is not None:pass
 code=active.returncode;active=None;(out/(name+'.stdout')).write_bytes(stdout);(out/(name+'.stderr')).write_bytes(stderr);event(name,exit=code,duration=round(time.monotonic()-began,6),codes=sorted(set(x.decode()for x in re.findall(rb'(?:B17|SETUP|LOCAL_POLICY)_[A-Z_]+',stderr+stdout))))
 assert not budget_abort.is_set(),'environment resource reserve crossed';assert code==expected,'official '+name+' exit '+str(code)+' expected '+str(expected);return json.loads(stdout)if stdout else None
try:
 for path,pin in[(pathlib.Path(h['archive']),'454f93338d81da904fde0ff345752c45873ab2723948348fdb7ec277f16fd9fb'),(pathlib.Path(h['directory'])/'controller-service.sh','9e507c13a1ac9f7dce3d76943611e0f1b65f2c71fe4ccbbf680b832d81efd543'),(pathlib.Path(h['directory'])/'meshstrata-service','83a82e2eff609dadb61858557081997512460145a6905fb85e0a813adbe6ac4b'),(pathlib.Path(h['directory'])/'review-key.pub','f81c8216fc051173ff492e8c513dc7e8cfce883730e6332417f13c6cebdb4a14')]:assert c.sha(path)==pin
 assert not(inst.root/'etc/meshstrata-controller').exists()and not(inst.root/'etc/meshstrata-node').exists();assert not any((pathlib.Path(json.loads((inst.root/'.first-opt.json').read_text())['storage'])/n).exists()for n in('meshstrata-controller','meshstrata-node'));proof['clean_prepare']=json.loads((run/(case+'-clean-prepare.json')).read_text());proof['new_product_identity']=True;c.bind(inst,h);proof['verify']=invoke('verify');proof['check_input']=invoke('check_openrc');proof['no_OpenSSL']=inst.cli('sh','-c','command -v openssl',check=False).returncode!=0;proof['no_Python']=inst.cli('sh','-c','command -v python3',check=False).returncode!=0;assert proof['no_OpenSSL']and proof['no_Python']
 phase='new_trusted_local_inputs';sec=inst.root/'secure';sec.chmod(0o700);pin=old.tls(out/'test-tls')
 for src,dest in [('ca.pem','web-ca.pem'),('web.pem','web-cert.pem'),('web.key','web-key.pem')]:p=sec/dest;p.write_bytes((out/'test-tls'/src).read_bytes());p.chmod(0o600)
 web,control=c.lib.port(),c.lib.port();origin='https://127.0.0.1:'+str(web);node_origin='https://127.0.0.1:'+str(control);http=c.lib.HTTP(origin,sec/'web-ca.pem');echo=c.lib.TCP(('127.0.0.1',0),c.lib.Echo);threading.Thread(target=echo.serve_forever,daemon=True).start();servers.append(echo);cover_ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);cover_ctx.minimum_version=ssl.TLSVersion.TLSv1_3;cover_ctx.load_cert_chain(out/'test-tls/web.pem',out/'test-tls/web.key');cover=c.lib.TCP(('127.0.0.1',0),c.lib.Reality);cover.context=cover_ctx;threading.Thread(target=cover.serve_forever,daemon=True).start();servers.append(cover);c.lib.write(out/'private-session.json',dict(password=password,origin=origin,node_origin=node_origin,canary=echo.server_address[1]));sampler=threading.Thread(target=sample,daemon=True);sampler.start();values={'--public-origin':origin,'--listen':'127.0.0.1:'+str(web),'--control-origin':node_origin,'--control-listen':'127.0.0.1:'+str(control),'--canary':'127.0.0.1:'+str(echo.server_address[1]),'--tls-mode':'import','--tls-cert-file':'/secure/web-cert.pem','--tls-key-file':'/secure/web-key.pem','--web-ca-file':'/secure/web-ca.pem','--web-ca-fingerprint':pin}
 phase='fresh_formal_both_first_execution';v=invoke('install_both_first',values,expected=3,stdin=json.dumps(dict(username='admin',password=password)).encode());assert v['state']=='node_setup_required'and v['controller_installed']and v['controller_initialized']and not v['node_installed'];proof['first_state']=v['state'];proof['first_Controller_service']=inst.service_snapshot('controller',h['roles']['controller']['sha256']);assert http.raw('GET','/readyz',status=(200,),authenticated=False)[2]==200;assert not(inst.root/'etc/meshstrata-node').exists();event('documented_exit3_Controller_installed_HTTPS200_Node_absent');body,_,_=http.raw('GET','/',status=(200,),authenticated=False);proof['served_index_sha256']=hashlib.sha256(body).hexdigest()
 phase='fresh_UI_plan_and_input';ui=out/'browser';ui.mkdir(mode=0o700);pool=c.lib.port()
 while pool>65531:pool=c.lib.port()
 metadata=dict(root=str(c.ROOT),output=str(ui),origin=origin,password=password,node_origin=node_origin,pool=pool,canary_port=echo.server_address[1],reality_destination='127.0.0.1:'+str(cover.server_address[1]),key_sha256='9f76c35df648cd579e126ca5ec32bb39aeeb18c14d0c856258588b5c0e2e2678',installer_sha256=c.sha(c.ROOT/'.local/b16rc-delivery/meshstrata-b16-local-rc1/roles/node/meshstrata-installer'),web_cert_file=str(out/'test-tls/web.pem'));c.lib.write(out/'browser-input.json',metadata);env=dict(os.environ,LD_LIBRARY_PATH=str(c.ROOT/'.local/browser-check/libs/usr/lib/x86_64-linux-gnu'),FONTCONFIG_FILE=str(c.ROOT/'.local/browser-check/fonts.conf'));cg=pathlib.Path((inst.root/'.cd-cgroup').read_text().strip())
 def own_browser():(cg/'cgroup.procs').write_text(str(os.getpid()))
 with(out/'browser.log').open('wb')as f:browser=subprocess.Popen(['node',str(pathlib.Path(__file__).with_name('first_browser.mjs')),str(out/'browser-input.json')],stdout=f,stderr=f,env=env,start_new_session=True,preexec_fn=own_browser)
 end=time.monotonic()+100
 while not(ui/'install-request.json').exists():
  assert browser.poll()is None,'actual UI failed before installation handoff';assert time.monotonic()<end,'UI input bounded wait';time.sleep(.2)
 request=json.loads((ui/'install-request.json').read_text());input_path=pathlib.Path(request['input_file']);ca_path=pathlib.Path(request['ca_file']);assert input_path.parent==ca_path.parent==ui;data=json.loads(input_path.read_text());assert data['plan']['node_id']==request['node_id'];assert hashlib.sha256(ssl.PEM_cert_to_DER_cert(ca_path.read_text())).hexdigest()==request['ca_fingerprint'];inst.secrets.append(data['enrollment_token']);old_node=json.loads((ram/'alpine-root/etc/meshstrata-node/agent.json').read_text())['control']['node_id'];assert request['node_id']!=old_node;shutil.copyfile(input_path,sec/'node-setup.input');(sec/'node-setup.input').chmod(0o600);shutil.copyfile(ca_path,sec/'node-control-ca.pem');(sec/'node-control-ca.pem').chmod(0o600);proof['fresh_Node_ID_distinct_from_old']=True;event('actual_UI_created_new_Node_plan_and_downloaded_unmodified_restricted_input')
 phase='documented_formal_both_continuation';v=invoke('install_both_continue',{'--node-input':'/secure/node-setup.input','--node-ca-file':'/secure/node-control-ca.pem','--node-ca-fingerprint':request['ca_fingerprint'],'--api-endpoint':origin.removeprefix('https://'),'--protect-endpoint':node_origin.removeprefix('https://')},extra=['--approve-local-policy']);assert v['state']=='both_installed'and v['node_installed'];proof['continuation_state']=v['state'];cfg=json.loads((inst.root/'etc/meshstrata-node/agent.json').read_text());assert cfg['control']['node_id']==request['node_id'];proof['services']=dict(controller=inst.service_snapshot('controller',h['roles']['controller']['sha256']),node=inst.service_snapshot('agent','18e89436d9576c73edd49615532cd08f3fc3073028d28e3ee8a2b88606981e87'));assert http.raw('GET','/readyz',status=(200,),authenticated=False)[2]==200;proof['first_to_both_services_HTTPS_seconds']=round(time.monotonic()-first_start,6);c.lib.write(ui/'install-result.json',dict(result='pass'));event('both_services_exact_UID_exe_OpenRC_started_and_HTTPS200')
 phase='explicit_UI_report_apply_current_ready';assert browser.wait(timeout=110)==0,'UI report/apply/observe failed';proof['browser']=json.loads((ui/'result.json').read_text());assert proof['browser']['result']=='pass';http.api('POST','/api/v1/auth/login',dict(username='admin',password=password),status=(204,));http.csrf=http.api('GET','/api/v1/auth/session')['csrf_token'];ready=http.api('GET','/api/v1/nodes/'+request['node_id']+'/setup');assert ready['state']=='ready'and ready['prepared']['preparation']['observation']['current'];proof['current_ready']=True;event('actual_UI_report_explicit_apply_current_ready')
 phase='final_formal_health_and_status';proof['controller_health']=invoke('health',{'--component':'controller'},label='health-controller');proof['node_health']=invoke('health',{'--component':'node'},label='health-node');status=invoke('status');assert status['controller_active']and status['node_active'];proof['formal_two_services_active']=True;proof['final_HTTPS_status']=http.raw('GET','/readyz',status=(200,),authenticated=False)[2];proof['install_manifest_sha256']=c.sha(inst.root/'etc/meshstrata-controller/install-state.json');proof['install_intent_sha256']=c.sha(inst.root/'etc/meshstrata-controller/.meshstrata-controller-install');proof['versions']={role:json.loads(inst.cli(binary,'version').stdout)for role,binary in [('controller','/opt/meshstrata-controller/meshstrata-controller'),('agent','/opt/meshstrata-node/meshstrata-agent')]};proof['first_to_final_healthy_seconds']=round(time.monotonic()-first_start,6);result='pass';phase='complete';event('fresh_both_first_execution_and_documented_continuation_complete')
except BaseException as e:
 failure=dict(first_step=phase,type=type(e).__name__);(out/'private-traceback.txt').write_text(traceback.format_exc());event('first_anomaly_preserved',first_step=phase,type=type(e).__name__)
 if(out/'browser').exists():c.lib.write(out/'browser/install-result.json',dict(result='fail',failure=failure))
 with contextlib.suppress(Exception):c.lib.write(out/'first-anomaly-snapshot.json',snapshot())
 for unit in('meshstrata-controller','meshstrata-node'):
  with contextlib.suppress(Exception):
   v=inst.cli('rc-service',unit,'status',check=False);(out/(unit+'-first-anomaly-status.stdout')).write_bytes(v.stdout);(out/(unit+'-first-anomaly-status.stderr')).write_bytes(v.stderr)
finally:
 if browser and browser.poll()is None:
  browser.terminate()
  with contextlib.suppress(subprocess.TimeoutExpired):browser.wait(10)
  if browser.poll()is None:browser.kill();browser.wait(5)
 stop.set()
 if sampler:sampler.join(8)
 for role in('agent','controller'):
  with contextlib.suppress(Exception):inst.service(role,'stop')
 for s in servers:
  with contextlib.suppress(Exception):s.shutdown();s.server_close()
 proof['roles_stopped_before_init_cleanup']=not any(c.processes(inst.root,k)for k in('meshstrata-controller','meshstrata-agent','mihomo'));proof['budget_abort']=budget_abort.is_set();rows=[json.loads(x)for x in(out/'timeline.jsonl').read_text().splitlines()]if(out/'timeline.jsonl').exists()else[];proof['resource_sample_summary']=dict(samples=len(rows),minimum_root_free_bytes=min((x['root_free']for x in rows),default=free(c.ROOT)),minimum_tmp_free_bytes=min((x['tmp_free']for x in rows),default=free(ram)));c.lib.write(out/'result.json',dict(result=result,phase=phase,failure=failure,proof=proof,events=events,seconds=round(time.monotonic()-start,6)));print(json.dumps(dict(result=result,phase=phase,failure=failure)),flush=True)
raise SystemExit(0 if result=='pass'else 1)
