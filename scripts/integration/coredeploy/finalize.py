#!/usr/bin/env python3
"""Scoped independent delivery evidence, never promote OpenRC status disagreement."""
import ast,base64,collections,datetime,hashlib,json,os,pathlib,stat,subprocess,sys
sys.dont_write_bytecode=True
from environment import ROOT,owned
from support import sha
def load(p):return json.loads(p.read_text())
def write(p,d):p.write_text(json.dumps(d,indent=2)+'\n');p.chmod(0o600)
def main():
 run,ram=owned(pathlib.Path(sys.argv[1]));h=load(run/'reviewed-handoff.json');review=load(run/'independent-review.json');cleanup=load(run/'cleanup-proof.json');ubp=load(ram/'ubuntu-prefix1/result.json');ub0=load(ram/'ubuntu-journey1/result.json');ub=load(ram/'ubuntu-resume1/result.json');alp=load(ram/'alpine-prefix1/result.json');al0=load(ram/'alpine-journey1/result.json');al=load(ram/'alpine-journey2/result.json');alc=load(ram/'alpine-controller-cold2/result.json');assert ubp['result']==alp['result']=='pass_controller_only_and_both_prefix';assert ub['result']==alc['result']=='pass';assert alp['proof']['no_OpenSSL'];p=ub['proof']
 for flag in('active_and_confirmed_revoked_baseline','wrong_version_refused_before_target_write','restore_admin_login_active_forwarding_revoked_denial','fixture_mount_view_path_fixed','own_source_processes_stopped','own_restored_processes_stopped'):assert p[flag],flag
 assert p['wrong_role']['exit_code']!=0;assert p['backup']['components']==p['restore']['components']==2;assert p['backup']['backup_id']==p['restore']['backup_id'];assert p['restore']['admin_sessions_invalidated'];assert ub0['failure']['first_step']=='empty_restore_view_original_UID_CLI';assert b'nsenter: failed to execute /bin/su'in(ram/'ubuntu-journey1/restored-controller.log').read_bytes()
 for role,expected in[('controller',h['roles']['controller']['sha256']),('node','18e89436d9576c73edd49615532cd08f3fc3073028d28e3ee8a2b88606981e87')]:assert p['services'][role]['process']['sha256']==expected
 assert len(p['running_native'])==1 and p['running_native'][0]['sha256']=='19cbe7ba1523a92ed2d0a30716ea093de57db05b7844db23de2b9c21fd7a1afa'
 installed=load(ram/'alpine-journey2/install_both_continue.stdout');assert installed['state']=='both_installed'and installed['node']['receipt']['state']=='accepted';node=al['proof']['same_original_node_id'];ready=load(ram/'alpine-journey2'/('status-'+node+'.json'));assert ready['state']=='ready';input_path=ram/'alpine-root/secure/node-setup.input';assert sha(input_path)==al['proof']['same_original_input_sha256'];assert load(input_path)['plan']['node_id']==node
 observations=[json.loads(x)for x in(ram/'alpine-journey2/service-observation.jsonl').read_text().splitlines()];https=collections.Counter(str(x.get('https_status',x.get('https_error_type')))for x in observations);rc=collections.Counter(str(x.get('openrc_status_exit',x.get('openrc_error_type')))for x in observations);assert https['200']>0 and rc['3']>0;assert b'B17_HTTPS_OR_SERVICE_UNAVAILABLE'in(ram/'alpine-journey1/install_both_continue.stderr').read_bytes();assert alc['proof']['backup']['components']==alc['proof']['restore']['components']==1 and alc['proof']['ordinary_original_UID_login_and_pending_catalog_record'];assert alc['proof']['own_processes_stopped']
 preserved={}
 for platform,data in load(run/'prepared.json')['sources'].items():
  source=pathlib.Path(data['source']);assert all(sha(source/k)==v for k,v in data['records'].items());preserved[platform]=True
 for platform in('ubuntu','alpine'):
  assert cleanup[platform]['own_cgroup_absent']and cleanup[platform]['all_data_preserved'];cache=load(run/(platform+'-reconstructible-binaries.json'));root=ram/(platform+'-root');assert all(sha(root/f)==v for f,v in cache['preserved'].items());assert all(not(root/x['path']).exists()and sha(pathlib.Path(x['source']))==x['sha256']for x in cache['records'])
 patterns=set()
 def add(value):
  if isinstance(value,str):value=value.encode()
  if isinstance(value,bytes)and len(value)>=8:patterns.update((value,base64.b64encode(value),base64.urlsafe_b64encode(value),value.hex().encode()))
 def walk(v):
  if isinstance(v,dict):
   for k,x in v.items():
    if k in('password','token','enrollment_token','private','key_der','csrf_token','secret'):add(x)
    walk(x)
  elif isinstance(v,list):
   for x in v:walk(x)
 for platform in('ubuntu','alpine'):
  walk(load(ram/(platform+'-prefix1')/'private-session.json'));root=ram/(platform+'-root');walk(load(root/'secure/node-setup.input'));walk(load(root/'var/lib/meshstrata-node/identity/management-identity.json'));walk(load(root/'var/lib/meshstrata-node/setup/material.json'))
  for relative in('etc/meshstrata-controller/keys/master.key','var/lib/meshstrata-node/runtime/checkpoint.key','var/lib/meshstrata-node/runtime/api.key'):
   f=root/relative
   if f.is_file():add(f.read_bytes())
  key=root/'separate-recovery-keys/profile.key';assert key.is_file()and stat.S_IMODE(key.stat().st_mode)==0o600;add(key.read_bytes())
 for folder in ram.iterdir():
  if not folder.is_dir()or not any(x in folder.name for x in('journey','resume')):continue
  for f in folder.glob('full-*.json'):walk(load(f))
  f=folder/'private-business.json'
  if f.exists():
   for k,v in load(f).items():
    if k.startswith('url_'):add(v);add(v.rsplit('/',1)[-1])
 for f in ram.rglob('*'):
  if not f.is_file()or f.is_symlink()or f.suffix not in('.key','.pem'):continue
  b=f.read_bytes()
  if b'PRIVATE KEY'in b:add(b);add(b''.join(x for x in b.splitlines()if not x.startswith(b'---')))
 logs=[f for f in ram.rglob('*')if f.is_file()and not f.is_symlink()and f.suffix in('.log','.stdout','.stderr')];logs+=list(run.glob('*.log'));findings=[str(f.relative_to(ram))if f.is_relative_to(ram)else f.name for f in logs if any(x in f.read_bytes()for x in patterns)];assert not findings,'known secret pattern in test log';assert patterns
 role_versions={}
 for name,path in[('controller',pathlib.Path(h['roles']['controller']['directory'])/'meshstrata-controller'),('agent',ROOT/'.local/b16rc-delivery/meshstrata-b16-local-rc1/roles/node/meshstrata-agent'),('mihomo',ROOT/'.local/b16rc-delivery/meshstrata-b16-local-rc1/roles/node/mihomo')]:role_versions[name]=subprocess.run([str(path),'-v'if name=='mihomo'else'version'],capture_output=True,check=True,timeout=15).stdout.decode().strip()
 assert sha(pathlib.Path(h['directory'])/'meshstrata-service')==h['service_tool_sha256'];assert sha(pathlib.Path(h['archive']))==h['archive_sha256']
 status='partial_pass_Ubuntu_delivery_recovery_OpenRC_service_tracking_unresolved';result=dict(status=status,overall_declared_platform_role_acceptance=False,review=review,candidate={k:h[k]for k in('directory','archive','archive_sha256','bootstrap_sha256','service_tool_sha256','public_key_sha256','signed_index_sha256','manifest_sha256','roles','templates','scope','unsupported','service_restore_boundary')},role_versions_bound_to_actual_process_hashes=role_versions,ubuntu=dict(status='pass_installed_both_and_composite_cold_recovery',prefix=str(ram/'ubuntu-prefix1/result.json'),original_fixture_failure=str(ram/'ubuntu-journey1/result.json'),continued_same_image=str(ram/'ubuntu-resume1/result.json'),services=p['services'],native=p['running_native'],restored=p['restored_processes'],node_identity_hashes=p['node_identity'],restored_identity_hashes=p['restored_identity_hashes'],backup=p['backup'],restore=p['restore'],negative_role_exit=p['wrong_role']['exit_code'],negative_version_before_write=True,effective_and_revoked_identity_validation=True),alpine=dict(status='Controller_first_install_and_Controller_only_recovery_pass_OpenRC_service_consistency_not_accepted',no_OpenSSL=True,first_install=alp['proof']['service'],first_block=dict(step='same-profile both continuation before Node installation',code='B17_HTTPS_OR_SERVICE_UNAVAILABLE',private_result=str(ram/'alpine-journey1/result.json')),same_input_resume=dict(entry_state=installed['state'],report_accepted=True,explicit_apply_current_ready=True,node_id=node,input_sha256=al['proof']['same_original_input_sha256'],actual_failure='post-install Controller OpenRC service_snapshot returned stopped/status3',private_result=str(ram/'alpine-journey2/result.json')),observation=dict(samples=len(observations),HTTPS=dict(https),OpenRC=dict(rc),actual_Controller_processes=list({(v['pid'],v['start']):v for row in observations for v in row['controller']}.values())),composite_active_revoked_restore_not_run=True,Controller_only_backup=alc['proof']['backup'],Controller_only_restore=alc['proof']['restore'],ordinary_restored_Controller=alc['proof']['restored_process'],Controller_only_admin_login_catalog=True,root_cause_not_claimed=True),first_unresolved_gate='OpenRC service state diverges from HTTPS readiness and actual owned Controller during normal new-profile continuation; no product patch/reset or third install retry',cleanup=cleanup,old_B16_sources_unchanged=preserved,log_scan=dict(files=len(logs),nonempty_patterns=len(patterns),findings=0),private_run=str(run),private_RAM=str(ram),timestamp_utc=datetime.datetime.now(datetime.timezone.utc).isoformat())
 for f in(ROOT/'scripts/integration/coredeploy').glob('*.py'):ast.parse(f.read_text())
 public=[f for f in(ROOT/'scripts/integration/coredeploy').iterdir()if f.is_file()];assert not any(any(x in f.read_bytes()for x in patterns)for f in public);assert not any(x in json.dumps(result).encode()for x in patterns);result['public_scan']=dict(files=len(public),findings=0)
 write(run/'acceptance-result.json',result);write(ROOT/'.local/core-egress-deploy-observation.json',result);print(json.dumps(dict(status=status,overall_acceptance=False,Ubuntu='pass',Alpine='service_tracking_unresolved',log_scan=result['log_scan'],cleanup=True)))
if __name__=='__main__':main()
