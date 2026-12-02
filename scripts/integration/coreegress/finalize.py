#!/usr/bin/env python3
"""Export scoped facts; preserve raw API-sampler and teardown qualifications."""
import argparse,ast,base64,collections,datetime,hashlib,json,pathlib,re,os
ROOT=pathlib.Path(__file__).resolve().parents[3]
def load(p):return json.loads(p.read_text())
def sha(p):
 with p.open('rb')as f:return hashlib.file_digest(f,'sha256').hexdigest()
def write(p,v):p.write_text(json.dumps(v,indent=2)+'\n');p.chmod(0o600)
def main():
 p=argparse.ArgumentParser();p.add_argument('run',type=pathlib.Path);a=p.parse_args();run=a.run.resolve();assert run.parent==ROOT/'.local/coreegress';ram=pathlib.Path(load(run/'owner.json')['ram']);assert (ram/'owner.json').read_bytes()==(run/'owner.json').read_bytes();one=load(ram/'closed1/result.json');two=load(ram/'early2/result.json');ind=load(ram/'closed1/old-task-down-independent.json');timeline=[json.loads(x)for x in(ram/'closed1/timeline.jsonl').read_text().splitlines()];seen={k for row in timeline for k in row['tasks']};receipt=next(x for x in ind['receipts']if x['id']in seen and x['state']=='failed'and x['applied']==1 and x['verification']=='failed'and x['rollback_state']=='failed'and x['cleanup_state']=='pending'and x['error_code']=='RELEASE_FAILED');proof=one['proof'];stamp=lambda s:datetime.datetime.fromisoformat(s.replace('Z','+00:00'));assert stamp(proof['exit_stopped_at'])<=stamp(ind['at'])<stamp(proof['exit_restored_at']);assert one['result']=='product_breakpoint_same_intent_not_confirmed_within_90s'
 for key in('download_revoked_during_outage','entry_denial_independent_of_exit_during_outage','restored_authenticated_echo','same_controller_agent_processes','B_real_forwarding_after_restore','A_real_forwarding_denied_after_restore','B_identity_generation_port_install_task_unchanged','shared_link_publication_and_B_refs_preserved_bound','same_persisted_delete_intent','own_product_processes_stopped'):assert proof[key],key
 assert not proof['cleanup_confirmed_without_process_restart_or_new_DELETE']and not proof['A_ports_released'];assert proof['restoration_to_last_sample_seconds']>=90;assert all(x['state']=='reserved'and x['actually_bindable']for x in proof['A_ports']);assert proof['actual_processes_before_outage']==proof['actual_processes_after_restore']
 protected=load(run/'protected-before.json');assert all(sha(ROOT/k)==v for k,v in protected.items());cleanup=load(run/'cleanup-proof.json');assert cleanup['host_files_links_routes_unchanged']and cleanup['own_cgroup_absent'];assert all(c['proof'].get('own_product_processes_stopped')for c in(one,two))
 log_patterns=set()
 def add(v):
  if isinstance(v,str)and len(v)>=8:
   b=v.encode();log_patterns.update([b,base64.b64encode(b),base64.urlsafe_b64encode(b),b.hex().encode(),json.dumps(v)[1:-1].encode()])
 for folder in(ram/'closed1',ram/'early2'):
  add(load(folder/'private-session.json')['password'])
  for name in('A','B'):
   cfg=load(folder/('full-'+name+'.json'))
   for x in cfg['proxies']:
    for k in('password','uuid'):add(x.get(k))
  for p in folder.rglob('enroll.token'):add(p.read_text().strip())
  for p in folder.rglob('*.pem'):
   raw=p.read_text()
   if 'PRIVATE KEY'in raw:add(raw);add(''.join(s for s in raw.splitlines()if not s.startswith('---')))
  for line in(folder/'http-private.jsonl').read_text().splitlines():
   v=json.loads(line)
   if v['event']=='request':
    path=v.get('path','')
    if '/subscriptions/v1/'in path:add(path);add(path.rsplit('/',1)[-1]);add(load(folder/'private-session.json')['origin']+path)
   elif v['event']=='response':
    try:q=json.loads(base64.b64decode(v['body_base64']))
    except(ValueError,UnicodeDecodeError):continue
    if isinstance(q,dict):
     for key in('csrf_token','token','download_url'):add(q.get(key))
  for p in folder.rglob('management-identity.json'):
   def walk(v):
    if isinstance(v,dict):
     for k,x in v.items():
      if any(w in k.lower()for w in('private','secret','token')):add(x)
      walk(x)
    elif isinstance(v,list):
     for x in v:walk(x)
   walk(load(p))
 logs=[p for folder in(ram/'closed1',ram/'early2')for p in folder.rglob('*.log')];findings=[str(p)for p in logs if any(x in p.read_bytes()for x in log_patterns)];assert not findings,'known secret in log';assert log_patterns
 def code_counts(folder):
  counts=collections.Counter()
  for p in(folder/'controller/logs').glob('*.log'):
   for line in p.read_text().splitlines():
    try:v=json.loads(line)
    except ValueError:continue
    code=v.get('code');stage=v.get('stage','unspecified')
    if code and re.fullmatch('[A-Z_]+',code):counts[(stage,code)]+=1
  return[dict(stage=k[0],code=k[1],count=n)for k,n in counts.items()]
 def case(c):
  q=c['proof'];return dict(raw_result=c['result'],raw_failure=c['failure'],seconds=c['seconds'],mode=c['mode'],outage_to_delete_seconds=q['outage_to_delete_seconds'],down_observation_seconds=q['down_observation_seconds'],restoration_observation_seconds=q['restoration_to_last_sample_seconds'],same_controller_agent_processes=q['same_controller_agent_processes'],same_persisted_delete_intent=q['same_persisted_delete_intent'],cleanup_confirmed=q['cleanup_confirmed_without_process_restart_or_new_DELETE'],survivor_real_forwarding=q['B_real_forwarding_after_restore'],revoked_entry_denied=q['A_real_forwarding_denied_after_restore'],entry_denial_independent_of_exit_during_outage=q['entry_denial_independent_of_exit_during_outage'],shared_link_and_refs_preserved=q['shared_link_publication_and_B_refs_preserved_bound'],ports=q['A_ports'],actual_processes_before=q['actual_processes_before_outage'],actual_processes_after=q['actual_processes_after_restore'],full_configuration_sha256=q['full_configuration_sha256'],private_result=c['private_output']+'/result.json')
 report=dict(status='product_breakpoint_confirmed_local_B16_cleanup_after_egress_recovery',first_failure=dict(case='closed1',step='only restore original controlled exit; observe original cleanup90s',expected='same persisted revocation converges to confirmed and releases reservation',actual='cleanup pending, no current cleanup task; ingress physically bindable but reservation reserved',old_task_precondition=receipt,precondition_at=ind['at'],precondition_evidence=str(ram/'closed1/old-task-down-independent.json')),candidate=dict(name='i04-b16-local-rc1',archive_sha256='48b58d2eb40d4cc5d5d14f0b33e6e0aded47084f67bad17b6baf10d3b462615e',pins=one['pins'],signature=proof['signature'],versions=proof['versions']),cases=dict(closed1=case(one),early2=case(two)),fixture_qualification='closed1 raw sampler did not keep superseded task IDs and reports false branch flags; independent same-window persisted exact old-task receipt proves Applied/failed/RELEASE_FAILED before restore. launch source retained; early2 sampler keeps historical IDs.',teardown_qualification='closed1 subsequent separate survivor cleanup remained pending within90s; does not replace the first failure. All owned processes and namespace stopped; forced resource shutdown is not business cleanup confirmation.',controller_codes=dict(closed1=code_counts(ram/'closed1'),early2=code_counts(ram/'early2')),scope='local isolated loopback network, one dual-hop SS2022 route per case, two complete HTTPS subscriptions, fixed Mihomo TUN-off explicit proxy/client test.local mapping; no host DNS/TUN edits, external targets, physical cross-host or protocol matrix',reproduction=dict(entry='scripts/integration/coreegress/run.py <new-private-run> --name <new-case> --mode closed --down-budget 90',prerequisites='prepare.py then manage.py start server, enter owned network/PID/mount namespace and cgroup; readonly trusted B16 release; normal temporary CLI-managed nodes, policy and subscriptions; no SQL writes, no A DELETE replay',first_case_source=str(run/'run-at-launch.py'),current_source='scripts/integration/coreegress/run.py',restore_condition='restore exact HTTP proxy address and credential only; keep original Controller/Agent PIDs, do not validate target again after outage'),cleanup=cleanup,protected_report_hashes=protected,log_scan=dict(files=len(logs),nonempty_patterns=len(log_patterns),findings=0),private_ram=str(ram),timestamp_utc=datetime.datetime.now(datetime.timezone.utc).isoformat())
 artifacts=[p for p in(ROOT/'scripts/integration/coreegress').iterdir()if p.is_file()];artifact_findings=[p.name for p in artifacts if any(x in p.read_bytes()for x in log_patterns)];assert not artifact_findings,'known secret in public source/report';assert not any(x in json.dumps(report).encode()for x in log_patterns),'known secret in machine report';report['public_artifact_scan']=dict(files=len(artifacts),findings=0)
 for p in(ROOT/'scripts/integration/coreegress').glob('*.py'):ast.parse(p.read_text())
 write(run/'acceptance-result.json',report);write(ROOT/'.local/core-egress-recovery-observation.json',report);print(json.dumps(dict(status=report['status'],cases={k:dict(cleanup_confirmed=v['cleanup_confirmed'],raw_result=v['raw_result'])for k,v in report['cases'].items()},log_scan=report['log_scan'],cleanup=True)))
if __name__=='__main__':main()
