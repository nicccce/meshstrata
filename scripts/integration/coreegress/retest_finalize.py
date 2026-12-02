#!/usr/bin/env python3
"""Finalize the independent signed Controller delta run, preserving baseline evidence."""
import argparse,ast,base64,datetime,hashlib,json,pathlib
ROOT=pathlib.Path(__file__).resolve().parents[3]
def load(p):return json.loads(p.read_text())
def sha(p):
 with p.open('rb')as f:return hashlib.file_digest(f,'sha256').hexdigest()
def write(p,v):p.write_text(json.dumps(v,indent=2)+'\n');p.chmod(0o600)
def main():
 a=argparse.ArgumentParser();a.add_argument('run',type=pathlib.Path);args=a.parse_args();run=args.run.resolve();assert run.parent==ROOT/'.local/coreegress';ram=pathlib.Path(load(run/'owner.json')['ram']);assert (ram/'owner.json').read_bytes()==(run/'owner.json').read_bytes();out=ram/'terminal1';raw=load(out/'result.json');p=raw['proof'];passed=raw['result']=='pass_terminal_failed_task_branch'and raw['failure']is None
 timeline=[json.loads(x)for x in(out/'timeline.jsonl').read_text().splitlines()]if(out/'timeline.jsonl').exists()else[];precondition=load(out/'terminal-failure-before-restore.json')if(out/'terminal-failure-before-restore.json').exists()else None
 if passed:
  for k in('required_terminal_precondition_saved','download_revoked_during_outage','restored_authenticated_echo','same_controller_agent_processes','same_persisted_delete_intent','grant_origin_and_credential_binding_unchanged','cleanup_confirmed_without_process_restart_or_new_DELETE','B_real_forwarding_after_restore','A_real_forwarding_denied_after_restore','B_identity_generation_port_install_task_unchanged','shared_link_publication_and_B_refs_preserved_bound','A_ports_released','all_last_references_released_and_ports_rebindable','own_product_processes_stopped'):assert p[k],k
  assert precondition and datetime.datetime.fromisoformat(precondition['at'].replace('Z','+00:00'))<datetime.datetime.fromisoformat(p['exit_restored_at'].replace('Z','+00:00'))
  assert any(x['state']=='failed'and x['applied']==1 and x['verification']=='failed'and x['rollback_state']=='failed'and x['cleanup_state']=='pending'and x['error_code']=='RELEASE_FAILED'for x in precondition['persistent'])
  assert p['actual_processes_before_outage']==p['actual_processes_after_restore'];assert p['actual_processes_before_outage']['controller']['exe_sha256']=='ec73363b491a4d4817489138148d147e4a5ca6ffad6de617d9e5168fca56d4d0'
  for k in('exit_agent','ingress_agent'):assert p['actual_processes_before_outage'][k]['exe_sha256']=='18e89436d9576c73edd49615532cd08f3fc3073028d28e3ee8a2b88606981e87'
 sub_id=p['baseline_subscription_A']['id'];history=[];last=None
 for row in timeline:
  for i in row['audit']['intents']:
   if i['subscription_id']!=sub_id:continue
   key=(i.get('cleanup_generation'),i.get('cleanup_task_id'),i.get('cleanup_state'))
   if key!=last:history.append(dict(at=row['at'],stage=row['stage'],seconds_since_delete=row['since_delete'],intent_id=i['id'],cleanup_id=i.get('cleanup_id'),cleanup_generation=key[0],cleanup_task_id=key[1],cleanup_state=key[2]));last=key
 if passed:
  assert len({x['intent_id']for x in history})==1 and len({x['cleanup_id']for x in history})==1;successor=p['shared_reference_after_restore']['intents'];successor=next(x for x in successor if x['subscription_id']==sub_id);assert successor['cleanup_task_id']!=p['original_failed_task_id'];assert successor['cleanup_state']=='confirmed'
  old=timeline[-1]['tasks'][p['original_failed_task_id']];assert old['state']=='failed';new=timeline[-1]['tasks'][successor['cleanup_task_id']];assert new['state']=='succeeded'and all(x['applied']and x['cleanup']=='confirmed'and x['verification']=='verified'for x in new['nodes'])
 requests=[json.loads(x)for x in(out/'http-private.jsonl').read_text().splitlines()];deletes=[x for x in requests if x['event']=='request'and x['method']=='DELETE'and x['path']=='/api/v1/subscriptions/'+sub_id];assert len(deletes)==1;assert deletes[0]['data']==load(out/'original-delete-input.json')
 protected=load(run/'protected-before.json');assert all(sha(ROOT/k)==v for k,v in protected.items());cleanup=load(run/'cleanup-proof.json');assert cleanup['host_files_links_routes_unchanged']and cleanup['own_cgroup_absent'];assert p.get('own_product_processes_stopped')
 patterns=set()
 def add(v):
  if isinstance(v,str)and len(v)>=8:
   b=v.encode();patterns.update((b,base64.b64encode(b),base64.urlsafe_b64encode(b),b.hex().encode(),json.dumps(v)[1:-1].encode()))
 def walk(v):
  if isinstance(v,dict):
   for k,x in v.items():
    if any(w in k.lower()for w in('password','private','token','secret')):add(x)
    walk(x)
  elif isinstance(v,list):
   for x in v:walk(x)
 add(load(out/'private-session.json')['password'])
 for f in('A','B'):walk(load(out/('full-'+f+'.json')))
 for x in requests:
  if x['event']=='request':
   walk(x.get('data'));path=x.get('path','')
   if '/subscriptions/v1/'in path:add(path);add(path.rsplit('/',1)[-1]);add(load(out/'private-session.json')['origin']+path)
  else:
   try:v=json.loads(base64.b64decode(x['body_base64']))
   except(ValueError,UnicodeDecodeError):continue
   walk(v)
   if isinstance(v,dict):add(v.get('csrf_token'));add(v.get('download_url'))
 for f in out.rglob('*.pem'):
  raw_pem=f.read_text()
  if 'PRIVATE KEY'in raw_pem:add(raw_pem);add(''.join(x for x in raw_pem.splitlines()if not x.startswith('---')))
 for f in out.rglob('management-identity.json'):walk(load(f))
 for f in out.rglob('enroll.token'):add(f.read_text().strip())
 logs=list(out.rglob('*.log'));assert patterns;assert not any(any(s in f.read_bytes()for s in patterns)for f in logs),'known secret found in own log'
 result=dict(status='pass_independent_terminal_failure_same_intent_recovery'if passed else'first_breakpoint_independent_candidate_retest',candidate=p.get('candidate_signature'),baseline_signature=p.get('signature'),pins=raw['pins'],versions=p.get('versions'),raw_result=raw['result'],raw_failure=raw['failure'],scope='one local isolated dual-hop SS2022 route, two complete HTTPS subscriptions, controlled authenticated HTTP egress; TUN-off explicit proxy with client-only test.local mapping; no installation replacement, external T04 or full release claim',precondition=precondition,original_delete_count=1,original_delete_body_sha256=sha(out/'original-delete-input.json'),intent_generation_task_history=history,recovery_seconds=p.get('restoration_to_last_sample_seconds'),outage_to_delete_seconds=p.get('outage_to_delete_seconds'),exit_down_observation_seconds=p.get('down_observation_seconds'),processes_before=p.get('actual_processes_before_outage'),processes_after=p.get('actual_processes_after_restore'),grant_origin_binding=p.get('original_grant_binding'),proof_flags={k:v for k,v in p.items()if isinstance(v,bool)},A_released_ports=p.get('A_ports'),shared_reference_snapshot=p.get('shared_reference_after_restore'),last_reference_snapshot=p.get('last_reference_snapshot'),full_configuration_sha256=p.get('full_configuration_sha256'),private_output=str(out),cleanup=cleanup,baseline_preserved_hashes=protected,log_scan=dict(files=len(logs),nonempty_patterns=len(patterns),findings=0),source_at_launch_sha256=(run/'source-at-launch.sha256').read_text().strip(),elapsed_seconds=raw['seconds'],timestamp_utc=datetime.datetime.now(datetime.timezone.utc).isoformat())
 artifacts=[x for x in(ROOT/'scripts/integration/coreegress').glob('retest*')if x.is_file()];artifacts+=[ROOT/'scripts/integration/coreegress/RETEST-RESULT.md'];artifacts=[x for x in artifacts if x.exists()];assert not any(any(s in f.read_bytes()for s in patterns)for f in artifacts);assert not any(s in json.dumps(result).encode()for s in patterns);result['public_scan']=dict(files=len(artifacts),findings=0)
 for f in(ROOT/'scripts/integration/coreegress').glob('retest*.py'):ast.parse(f.read_text())
 write(run/'acceptance-result.json',result);write(ROOT/'.local/core-egress-recovery-retest-observation.json',result);print(json.dumps(dict(status=result['status'],recovery_seconds=result['recovery_seconds'],original_delete_count=1,generation_transitions=len(history),cleanup=True,log_scan=result['log_scan'])))
if __name__=='__main__':main()
