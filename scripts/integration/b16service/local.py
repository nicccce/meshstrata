#!/usr/bin/env python3
"""Signed B16 candidate: actual installers/init services, bounded real-file faults."""
import argparse,base64,contextlib,errno,hashlib,importlib.util,json,os,shutil,socket,ssl,subprocess,sys,threading,time,traceback
from pathlib import Path
sys.dont_write_bytecode=True
from environment import ROOT,owned,target,command
from support import *
spec=importlib.util.spec_from_file_location('q1alib',ROOT/'scripts/integration/i04q1a/local.py');q=importlib.util.module_from_spec(spec);spec.loader.exec_module(q);lib=q.lib

def main():
 p=argparse.ArgumentParser();p.add_argument('--run',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--resume-source',type=Path);p.add_argument('--completed-prefix',type=Path);a=p.parse_args();envrun=owned(a.run);out=a.output.resolve();assert out.parent==envrun and not out.exists();os.umask(0o077);out.mkdir(mode=0o700)
 h=json.loads((envrun/'candidate.json').read_text());rc=Path(h['directory']);package=Path(h['node_package']);controller=Path(h['roles']['controller']['path']);agent=Path(h['roles']['agent']['path']);kernel=package/'mihomo'
 for role in h['roles'].values():assert sha(role['path'])==role['sha256']
 pid,_=target(envrun,'ubuntu');assert os.readlink('/proc/self/ns/net')==os.readlink(f'/proc/{pid}/ns/net')
 previous=json.loads((a.resume_source/'private-session.json').read_text())if a.resume_source else None
 reference_cfg=json.loads((target(envrun,'ubuntu')[1]/'etc/meshstrata-node/agent.json').read_text())if previous else None
 echo_port=int(reference_cfg['runtime']['provisioning']['egress_probes'][0].rsplit(':',1)[1])if previous else 0
 run=q.Run(out,controller,agent,kernel);echo=lib.TCP(('127.0.0.1',echo_port),lib.Echo);run.echo='127.0.0.1:%d'%echo.server_address[1];threading.Thread(target=echo.serve_forever,daemon=True).start()
 events=[];nodes={};proofs={};mounts=set();phase='candidate_install';failure=None;result='fail';start=time.monotonic();initial_free=shutil.disk_usage(ROOT).free
 def event(step,**data):
  events.append(dict(step=step,at=lib.stamp(),**data));lib.write(out/'events.json',events);print(step,flush=True)
 def cfg_path(name):return target(envrun,name)[1]/'etc/meshstrata-node/agent.json'
 def change(name,**values):
  path=cfg_path(name);cfg=json.loads(path.read_text());cfg.update(values);path.write_text(json.dumps(cfg));return cfg
 def observe(name):
  key=nodes[name]['id']
  def submit():
   try:
    v=run.http.api('GET','/api/v1/nodes/'+key);return run.http.api('POST','/api/v1/nodes/'+key+'/observe',dict(expected_revision=v['revision'],idempotency_key=lib.ident('observe')),status=(200,202))
   except AssertionError:return None
  return wait(submit,35)
 def warning(name,expected_state):
  # Actual local permissions fault only to solicit a production WARN via normal
  # Controller Observe; no fabricated logger endpoint, code hook or error return.
  root=target(envrun,name)[1];binary=root/'opt/meshstrata-node/mihomo';mode=binary.stat().st_mode&0o777
  try:
   binary.chmod(0);observe(name)
   value=wait(lambda:(v if(v:=health(envrun,name))and v['logging']['state']==expected_state else None),25)
  finally:binary.chmod(mode)
  assert sha(binary)==sha(kernel)
  return value
 def install(name):
  nonlocal phase
  phase='ordinary_signed_installer_'+name;_,root=target(envrun,name);(root/'candidate').mkdir(mode=0o755,exist_ok=True)
  mount_cmd(envrun,name,'mount','--bind',rc,root/'candidate');mount_cmd(envrun,name,'mount','-o','remount,bind,ro',root/'candidate')
  trusted=root/'trusted';secure=root/'secure';trusted.chmod(0o700);secure.chmod(0o700)
  material=run.http.api('POST','/api/v1/nodes',dict(expected_revision=0,idempotency_key=lib.ident('issue'),name='B16 formal '+name,connection_mode='direct',role='node',control_address='127.0.0.1',proxy_address='127.0.0.1'));run.passwords.append(material['token']);key=material['node_id'];lib.write(trusted/'controller-ca.pem',material['ca_pem'])
  first=run.pool();choices=dict(protocol='vless',listen_address='127.0.0.1',requested_port=0,pool_first=first,pool_last=first+3,advertise_host='127.0.0.1',reality_destination=run.destination,server_names=['test.local'],dns=dict(bootstrap=['127.0.0.1'],resolvers=['127.0.0.1'],ipv6=False),canary=dict(host='127.0.0.1',port=echo.server_address[1]),allowed_next_nodes=[])
  plan=run.http.api('POST','/api/v1/nodes/'+key+'/setup-plan',dict(expected_revision=material['revision'],idempotency_key=lib.ident('plan'),contract='meshstrata.setup.v1',choices=choices),status=(200,));lib.write(secure/'input',dict(contract='meshstrata.setup.v1',plan=plan,enrollment_token=material['token']))
  flags=['--controller',run.node_origin,'--ca-file','/trusted/controller-ca.pem','--ca-fingerprint',material['ca_fingerprint'],'--api-endpoint',run.origin.removeprefix('https://'),'--protect-endpoint','127.0.0.1:1999','--approve-local-policy','--input-stdin']
  args=['sh','/candidate/rc.sh','--trust-key','/candidate/review-key.pub','--trust-key-sha256',h['public_key_sha256'],'--verifier-sha256',h['verifier_sha256'],'installer',*flags]
  proc=run_cmd(envrun,name,'sh','-c','exec "$@" < /secure/input','--',*args,check=False,timeout=150);lib.write(out/(name+'-installer.log'),proc.stderr);assert proc.returncode==0,'real signed candidate installer refused; check private sanitized evidence'
  receipt=json.loads(proc.stdout);assert all(receipt[k]for k in ('installed','service_running','setup_reported','package_verified'));(secure/'input').unlink()
  cfg=json.loads(cfg_path(name).read_text());assert all(not cfg.get(k)for k in ('log_file_bytes','log_files','log_total_bytes','log_retention_seconds'))
  v=wait(lambda:health(envrun,name));assert v['logging']['state']=='ready';proof=service_proof(envrun,name,package)
  reported=run.http.api('GET','/api/v1/nodes/'+key+'/setup');assert reported['state']=='reported';run.http.api('POST','/api/v1/nodes/'+key+'/setup-apply',dict(expected_revision=plan['node_revision'],idempotency_key=lib.ident('apply'),contract='meshstrata.setup.v1',plan=reported['plan'],report=reported['report']),status=(202,));lib.wait_for(lambda:run.ready(key),45)
  nodes[name]=dict(id=key);proofs[name]=dict(initial=proof,installer=receipt)
  event(name+'_same_signed_rc_installer_default_logging_real_service_report_apply_current_ready',proof=proof,default_policy=dict(file_bytes=5<<20,files=4,total_bytes=20<<20,retention_seconds=604800))
 try:
  if previous:
   assert a.resume_source.resolve().parent==envrun
   run.ccfg=a.resume_source/'controller.json';run.origin=previous['origin'];run.node_origin=previous['node_origin'];run.password=previous['password'];run.passwords.append(run.password);run.http=lib.HTTP(run.origin,a.resume_source/'controller-keys/web-ca.pem');run.cp=run.launch(controller,run.ccfg,'controller-resumed');lib.wait_for(lambda:run.http.api('GET','/readyz'));run.login()
   ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.load_cert_chain(a.resume_source/'tls-fixture/cert.pem',a.resume_source/'tls-fixture/key.pem');run.destination=reference_cfg['runtime']['setup']['choices']['reality_destination'];run.reality=lib.TCP(('127.0.0.1',int(run.destination.rsplit(':',1)[1])),lib.Reality);run.reality.context=ctx;threading.Thread(target=run.reality.serve_forever,daemon=True).start()
   prior=json.loads((a.resume_source/'result.json').read_text());proofs.update(prior['proofs'])
   for name in ('ubuntu','alpine'):nodes[name]=dict(id=json.loads(cfg_path(name).read_text())['control']['node_id']);service(envrun,name,'start');wait(lambda:health(envrun,name));service_proof(envrun,name,package)
   event('reused_prior_same_candidate_real_install_report_apply_prefix_no_reinstall',source=str(a.resume_source))
  else:run.start_controller();run.fixture()
  lib.write(out/'private-session.json',dict(password=run.password,origin=run.origin,node_origin=run.node_origin));assert sha(Path(f'/proc/{run.cp.p.pid}/exe'))==h['roles']['controller']['sha256'];assert run.http.api('GET','/readyz')['logging']['state']=='ready';event('ordinary_signed_candidate_controller_https_admin_login_running_exe_bound',sha256=sha(Path(f'/proc/{run.cp.p.pid}/exe')))
  if not previous:
   for name in ('ubuntu','alpine'):install(name)
  for name in ('ubuntu','alpine'):
   if a.completed_prefix and name=='ubuntu':
    assert a.completed_prefix.resolve().parent==envrun
    prefix=json.loads((a.completed_prefix/'result.json').read_text());assert prefix['candidate_archive_sha256']==h['archive_sha256']and any('ubuntu_real_64KiB_tmpfs_ENOSPC'in e['step']for e in prefix['events'])
    phase='prepare_completed_prefix_readonly_continuation';service(envrun,name,'stop');change(name,log_file_bytes=16384,log_files=2,log_total_bytes=32768,log_retention_seconds=600);volume=log_volume(envrun,name);volume['filler'].unlink();mounts.add(name)
    event('reused_ubuntu_actual_rotation_idle_expiry_and_ENOSPC_same_pid_prefix',source=str(a.completed_prefix))
   else:
    phase='default_actual_stream_'+name;service(envrun,name,'stop');path=cfg_path(name);cfg=json.loads(path.read_text());[cfg.pop(k,None)for k in ('log_file_bytes','log_files','log_total_bytes','log_retention_seconds')];path.write_text(json.dumps(cfg));change(name,log_level='info');service(envrun,name,'start');wait(lambda:health(envrun,name));before=inventory(mounted_logs(envrun,name),'agent');assert before['total']>0;event(name+'_default_limits_actual_private_info_stream',inventory=before)
    phase='restricted_rotation_'+name;service(envrun,name,'stop');change(name,log_file_bytes=256,log_files=3,log_total_bytes=768,log_retention_seconds=600);service(envrun,name,'start');wait(lambda:health(envrun,name));first=inventory(mounted_logs(envrun,name),'agent',256,3,768)
    for _ in range(5):service(envrun,name,'restart');wait(lambda:health(envrun,name));inventory(mounted_logs(envrun,name),'agent',256,3,768)
    after=inventory(mounted_logs(envrun,name),'agent',256,3,768);assert len(after['names'])==3 and set(first['names'])-set(after['names']);assert health(envrun,name)['logging']['state']=='ready';proofs[name]['after_rotation']=service_proof(envrun,name,package)
    event(name+'_actual_init_restart_load_rotates_within_256x3_total768_no_stdout_stderr_copy',before=first,after=after,proof=proofs[name]['after_rotation'])
    phase='idle_real_retention_'+name;service(envrun,name,'stop');change(name,log_retention_seconds=1);service(envrun,name,'start');wait(lambda:health(envrun,name));wait(lambda:not list(mounted_logs(envrun,name).glob('agent.*.log')),5);assert health(envrun,name)['logging']['state']=='ready';event(name+'_real_one_second_idle_retention_no_test_clock_or_host_clock_change')
    phase='real_private_enospc_'+name;service(envrun,name,'stop');change(name,log_file_bytes=16384,log_files=2,log_total_bytes=32768,log_retention_seconds=600);volume=log_volume(envrun,name);mounts.add(name);assert os.statvfs(volume['path']).f_bavail==0
    service(envrun,name,'start');v=wait(lambda:(v if(v:=health(envrun,name))and v['logging']['state']=='degraded'else None),25);assert v['logging']['code']=='LOG_NO_SPACE';before_pids=set(pids(envrun,name));logging_failed=v['logging'];stat_before=os.statvfs(volume['path']);assert run.http.api('GET','/readyz')['status']=='ready'
    volume['filler'].unlink();v=warning(name,'ready');assert set(pids(envrun,name))==before_pids,'recovery must occur in same service process';actual=inventory(volume['path'],'agent',16384,2,32768);assert actual['total']>4096
    event(name+'_real_64KiB_tmpfs_ENOSPC_degraded_health_live_same_pid_recovers_after_space_restored',degraded=logging_failed,recovered=v['logging'],volume_bytes=stat_before.f_blocks*stat_before.f_frsize,free_before=stat_before.f_bavail*stat_before.f_frsize,fixture_seed_bytes=4096,fixture_filler_bytes=volume['fixture_bytes'],inventory=actual)
   phase='real_readonly_log_mount_'+name;service(envrun,name,'stop');mount_cmd(envrun,name,'mount','-o','remount,ro',volume['mountpoint']);service(envrun,name,'start');v=wait(lambda:(v if(v:=health(envrun,name))and v['logging']['state']=='degraded'else None),25);assert v['logging']['code']=='LOG_IO_UNAVAILABLE';degraded=v['logging'];before_pids=set(pids(envrun,name));before_mounts={str(pid):log_mounts(pid)for pid in before_pids}
   mount_cmd(envrun,name,'mount','-o','remount,rw',volume['mountpoint']);parent_restored_status=health(envrun,name);namespace_restore=dict(before=before_mounts,parent_rw_status=parent_restored_status,after_parent_rw={str(pid):log_mounts(pid)for pid in before_pids})
   lib.write(out/(name+'-readonly-mount-restore.json'),namespace_restore)
   if name=='ubuntu':
    service(envrun,name,'restart');v=wait(lambda:(v if(v:=health(envrun,name))and v['logging']['state']=='ready'else None),25);assert set(pids(envrun,name))!=before_pids;recovery='ordinary systemd restart after parent log volume rw restores private mount namespace'
   else:
    v=warning(name,'ready');assert set(pids(envrun,name))==before_pids;recovery='OpenRC same Agent PID after shared mount rw and production log record'
   namespace_restore['after_recovery']={str(pid):log_mounts(pid)for pid in pids(envrun,name)};lib.write(out/(name+'-readonly-mount-restore.json'),namespace_restore)
   event(name+'_real_readonly_log_filesystem_health_live_recovers_after_rw',degraded=degraded,recovered=v['logging'],recovery=recovery,namespace_mount_restore=namespace_restore)
   phase='normal_control_after_faults_'+name;observe(name);lib.wait_for(lambda:run.ready(nodes[name]['id']),45);assert run.http.api('GET','/api/v1/nodes/'+nodes[name]['id'])['control']=='online';proofs[name]['after_fault_recovery']=service_proof(envrun,name,package)
   event(name+'_normal_controller_observe_current_ready_after_faults',proof=proofs[name]['after_fault_recovery'])
   # Preserve bounded volume evidence before teardown destroys only this mount.
   saved=out/(name+'-pressure-logs');saved.mkdir(mode=0o700)
   for f in volume['path'].glob('agent.*.log'):shutil.copyfile(f,saved/f.name)
   service(envrun,name,'stop');unmount_logs(envrun,name);mounts.remove(name)
  phase='controller_real_rotation';run.cp.stop();cfg=json.loads(run.ccfg.read_text());cfg.update(log_level='info',log_file_bytes=512,log_files=3,log_total_bytes=1536,log_retention_seconds=600);lib.write(run.ccfg,cfg);run.cp=run.launch(controller,run.ccfg,'controller-restricted');lib.wait_for(lambda:run.http.api('GET','/readyz'));run.login()
  webport=int(run.origin.rsplit(':',1)[1])
  for _ in range(40):
   with contextlib.suppress(OSError):
    with socket.create_connection(('127.0.0.1',webport),timeout=1)as s:s.sendall(b'not-a-TLS-record\r\n');s.shutdown(socket.SHUT_WR);s.recv(1024)
  inv=inventory(Path(json.loads(run.ccfg.read_text())['state_dir'])/'logs','controller',512,3,1536);assert len(inv['names'])==3 and inv['total']>512;assert run.http.api('GET','/readyz')['logging']['state']=='ready';event('ordinary_controller_real_bad_TLS_connection_load_rotates_limited_private_logs_health_live',inventory=inv,sha256=sha(Path(f'/proc/{run.cp.p.pid}/exe')))
  result='pass'
 except Exception as exc:
  failure=dict(first_step=phase,type=type(exc).__name__);raw=traceback.format_exc()
  for value in run.passwords+run.urls:
   if value:raw=raw.replace(value,'[redacted]')
  import re
  lib.write(out/'private-error.txt',re.sub(r'https?://[^\s\x22\x27<>]+','[URL redacted]',raw))
 finally:
  for name in ('alpine','ubuntu'):
   with contextlib.suppress(Exception):service(envrun,name,'stop')
   if name in mounts:
    with contextlib.suppress(Exception):
     _,root=target(envrun,name);mount_cmd(envrun,name,'mount','-o','remount,rw',root/'var/lib/meshstrata-node/logs');unmount_logs(envrun,name)
  try:run.close()
  except Exception:result='fail';failure=dict(first_step='secret_scan')
  echo.shutdown();echo.server_close()
  if hasattr(run,'reality'):run.reality.shutdown();run.reality.server_close()
  vals=run.passwords+run.urls+list(getattr(getattr(run,'http',None),'secrets',[]));patterns=[]
  for name in ('ubuntu','alpine'):
   _,root=target(envrun,name)
   for rel,key in [('var/lib/meshstrata-node/setup/material.json','private'),('var/lib/meshstrata-node/identity/management-identity.json','key_der')]:
    path=root/rel
    if path.exists():vals.append(json.loads(path.read_text())[key])
  for v in vals:
   if v:b=v.encode();patterns.extend([b,base64.b64encode(b),b.hex().encode()])
  logs=list(out.rglob('*.log'));findings=[str(p.relative_to(out))for p in logs if any(v in p.read_bytes()for v in patterns)]
  copies={p.name:p.stat().st_size for p in out.glob('controller*.log')};assert not any(copies.values()),'Controller stdout/stderr duplicate'
  if findings:result='fail';failure=dict(first_step='secret_scan')
  lib.write(out/'result.json',dict(result=result,failure=failure,events=events,proofs=proofs,candidate_archive_sha256=h['archive_sha256'],candidate_manifest_sha256=h['manifest_sha256'],role_sha256={k:v['sha256']for k,v in h['roles'].items()},template_sha256=h['templates'],versions={k:json.loads(subprocess.run([v['path'],'version'],capture_output=True,check=True).stdout)for k,v in h['roles'].items()if k in ('controller','agent')},seconds=round(time.monotonic()-start,3),controller_stdout_stderr_copies=copies,log_scan=dict(files=len(logs),patterns=len(patterns),findings=findings),all_owned_cli_processes_stopped=all(p.p.poll()is not None for p in run.processes),host_disk_free_before=initial_free,host_disk_free_after=shutil.disk_usage(ROOT).free,completed_prefix=str(a.completed_prefix)if a.completed_prefix else None,resume_source=str(a.resume_source)if a.resume_source else None,boundary='two actual init-managed signed node installations; ordinary signed Controller CLI; shared host kernel/private loopback; bounded log-only tmpfs faults; no host-full/host-logging policy/time/protocol matrix'))
  print('B16 formal-service result '+result,flush=True)
 return 0 if result=='pass'else 1
if __name__=='__main__':raise SystemExit(main())
