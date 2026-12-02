#!/usr/bin/env python3
"""Resume only the already restored Alpine image, retaining source/failed evidence."""
import pathlib,sys,json,os,threading,ssl,time,shlex,subprocess,contextlib,signal,traceback
sys.dont_write_bytecode=True
import complete as c
run,ram=c.owned(pathlib.Path(sys.argv[1]));case=sys.argv[2];source=ram/sys.argv[3];out=ram/sys.argv[4];assert source.parent==ram and source.is_dir();assert out.parent==ram and not out.exists();out.mkdir(mode=0o700);os.umask(0o077);inst=c.Instance(run,case,out);h=json.loads((run/'reviewed-handoff.json').read_text());session=json.loads((ram/'alpine-prefix1/private-session.json').read_text());business=json.loads((source/'private-business.json').read_text());old=json.loads((source/'result.json').read_text());view=ram/(case+'-recovery-view');assert json.loads((view/'.meshstrata-coredeploy-view').read_text())['run']==str(run);r=c.q.Run(out,pathlib.Path(h['roles']['controller']['directory'])/'meshstrata-controller',c.ROOT/'.local/b16rc-delivery/meshstrata-b16-local-rc1/roles/node/meshstrata-agent',c.ROOT/'.local/b16rc-delivery/meshstrata-b16-local-rc1/roles/node/mihomo');r.origin=session['origin'];r.node_origin=session['node_origin'];r.password=session['password'];r.http=c.lib.HTTP(r.origin,inst.root/'secure/web-ca.pem');cfg=json.loads((inst.root/'etc/meshstrata-node/agent.json').read_text());node=cfg['control']['node_id'];servers=[];children=[];proof={};phase='controlled_fixtures';result='fail'
def save():c.lib.write(out/'progress.json',dict(phase=phase,proof=proof))
def ordinary(binary,config,role):
 account=old['proof']['services'][role]['account'];argv=c.view_command(inst,view,'/bin/su','-s','/bin/sh','-c',shlex.join([binary,'run','-config',config]),account);p=c.lib.Owned(argv,out/('restored-'+role+'.log'),start_new_session=True);children.append(p);return p
try:
 echo=c.lib.TCP(('127.0.0.1',session['canary']),c.lib.Echo);r.target=c.lib.http.server.ThreadingHTTPServer(('127.0.0.1',0),c.lib.Target);ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.minimum_version=ssl.TLSVersion.TLSv1_3;ctx.load_cert_chain(ram/'alpine-journey1/tls-fixture/cert.pem',ram/'alpine-journey1/tls-fixture/key.pem');cover=c.lib.TCP(('127.0.0.1',int(cfg['runtime']['setup']['choices']['reality_destination'].rsplit(':',1)[1])),c.lib.Reality);cover.context=ctx;servers=[echo,r.target,cover]
 for s in servers:threading.Thread(target=s.serve_forever,daemon=True).start()
 phase='restored_program_submounts';proof['program_mounts']={}
 live=pathlib.Path('/proc')/str(inst.pid)/'root';magic=live/'..'/view.name
 for binary in ('meshstrata-controller','meshstrata-agent','mihomo'):
  src=live/'opt/meshstrata-node'/binary;dest=magic/'opt/meshstrata-node'/binary;expected=c.sha(src);before=c.sha(dest)
  if before!=expected:
   inst.ns_mount('mount','--bind',inst.root/'opt/meshstrata-node'/binary,view/'opt/meshstrata-node'/binary);inst.ns_mount('mount','-o','remount,bind,ro',view/'opt/meshstrata-node'/binary)
  assert c.sha(dest)==expected;proof['program_mounts'][binary]=dict(before_sha256=before,after_sha256=expected,bytes=dest.stat().st_size)
 save()
 phase='restored_UID_path_access';proof['path_access']={}

 for role,paths in [('controller',['/controller-delta/meshstrata-controller','/srv/recovered/controller/config.json']),('node',['/opt/meshstrata-node/meshstrata-agent','/srv/recovered/agent-000/config.json','/srv/recovered/agent-000/files/f000','/candidate/roles/node/mihomo','/var/lib/meshstrata-node'])]:
  account=old['proof']['services'][role]['account'];cmd=' && '.join('test -r '+shlex.quote(p) for p in paths);v=subprocess.run(c.view_command(inst,view,'/bin/su','-s','/bin/sh','-c',cmd,account),capture_output=True,timeout=10,start_new_session=True);proof['path_access'][role]=v.returncode
 save();assert all(v==0 for v in proof['path_access'].values()),'restored role path unreadable'
 phase='restored_controller_login';ordinary('/controller-delta/meshstrata-controller','/srv/recovered/controller/config.json','controller');c.lib.wait_for(lambda:r.http.api('GET','/readyz'),45);r.login();proof['controller_process']=c.processes(view,'meshstrata-controller');save()
 phase='restored_agent_online';agent=ordinary('/opt/meshstrata-node/meshstrata-agent','/srv/recovered/agent-000/config.json','node');samples=[];end=time.monotonic()+45
 while time.monotonic()<end:
  v=r.http.api('GET','/api/v1/nodes/'+node);samples.append(dict(at=c.lib.stamp(),control=v['control'],agent_wrapper_exit=agent.p.poll(),process=c.processes(view,'meshstrata-agent')));c.lib.write(out/'agent-samples.json',samples)
  if v['control']=='online':break
  if agent.p.poll()is not None:raise AssertionError('restored Agent wrapper exited')
  time.sleep(.5)
 else:raise AssertionError('restored Agent not online')
 proof['restored_agent_online']=True;c.lib.wait_for(lambda:r.current_observation(node),60);proof['current_observation']=True;save()
 phase='active_and_revoked_restored_business';r.fetch(business['url_drop'],status=(404,));raw,_,_=r.fetch(business['url_keep']);kept=json.loads(raw);drop=json.loads((source/'full-drop.json').read_text());p_good,good=r.client(kept);p_bad,bad=c.native_rejected(r,drop);good();assert all(r.denied(bad)for _ in range(2));assert r.http.api('GET','/api/v1/subscriptions/'+business['drop'])['revoked_at'];proof['active_forwarding_revoked_download_and_identity_rejected']=True;proof['restored_processes']={k:c.processes(view,k)for k in('meshstrata-controller','meshstrata-agent','mihomo')}
 for role,digest in [('meshstrata-controller',h['roles']['controller']['sha256']),('meshstrata-agent','18e89436d9576c73edd49615532cd08f3fc3073028d28e3ee8a2b88606981e87'),('mihomo',c.lib.LOCKED_SHA)]:assert len(proof['restored_processes'][role])==1 and proof['restored_processes'][role][0]['sha256']==digest
 phase='complete';result='pass'
except BaseException as e:
 proof['failure_type']=type(e).__name__;c.lib.write(out/'private-traceback.txt',traceback.format_exc())
finally:
 for role in('meshstrata-agent','meshstrata-controller'):
  for proc in c.processes(view,role):
   with contextlib.suppress(ProcessLookupError):os.kill(proc['pid'],signal.SIGTERM)
  with contextlib.suppress(Exception):c.wait(lambda:not c.processes(view,role),20)
 for p in reversed(r.processes+children):
  with contextlib.suppress(Exception):p.stop()
 with contextlib.suppress(Exception):subprocess.run(c.view_command(inst,view,'/bin/su','-s','/bin/sh','-c','/opt/meshstrata-node/meshstrata-agent stop-runtime -config /srv/recovered/agent-000/config.json',old['proof']['services']['node']['account']),capture_output=True,timeout=45,start_new_session=True)
 for s in servers:
  with contextlib.suppress(Exception):s.shutdown();s.server_close()
 proof['restored_roles_stopped']=not any(c.processes(view,k)for k in('meshstrata-controller','meshstrata-agent','mihomo'));c.lib.write(out/'result.json',dict(result=result,phase=phase,proof=proof,source=str(source)));print(json.dumps(dict(result=result,phase=phase,path_access=proof.get('path_access'))))
raise SystemExit(0 if result=='pass'else 1)
