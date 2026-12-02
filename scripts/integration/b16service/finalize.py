#!/usr/bin/env python3
"""Sanitized evidence, old RC4 pins, private secret scan and owned-resource checks."""
import base64,hashlib,json,os,sys
from pathlib import Path
sys.dont_write_bytecode=True
from environment import ROOT,owned
run=owned(Path(sys.argv[1]));source=Path(__file__).parent;load=lambda p:json.loads(p.read_text())
def sha(p):
 with Path(p).open('rb')as f:return hashlib.file_digest(f,'sha256').hexdigest()
first=load(run/'test1/result.json');prefix=load(run/'test2/result.json');completed=load(run/'test3/result.json');last=load(run/'last-run.json');finaldir=Path(last['output']);final=load(finaldir/'result.json');assert final['result']=='pass';assert load(run/'teardown.json')['result']=='pass'
h=load(run/'candidate.json');latest=load(ROOT/'.local/b16-rc-handoff.json');assert h['archive_sha256']==latest['archive_sha256']and h['roles']==latest['roles'];assert latest['assembly_recovery_smoke']=='pass'
for role in h['roles'].values():assert sha(role['path'])==role['sha256']
old=load(ROOT/'.local/localrc-delivery/REVIEW-PINS.json');rc4=Path(old['directory']);old_files={Path(old['archive']):old['archive_sha256'],rc4/'rc.sh':old['bootstrap_sha256'],rc4/'meshstrata-rc':old['verifier_sha256'],rc4/'RC.json':old['rc_index_sha256']}
assert all(sha(p)==digest for p,digest in old_files.items())
secrets=[]
for folder in sorted(p.name for p in run.glob('test*')if p.is_dir()):
 p=run/folder
 if(p/'private-session.json').exists():secrets.append(load(p/'private-session.json')['password'].encode())
for root in [run/(n+'-root')for n in ('ubuntu','alpine')]+list((run/'preserved-test1-install').glob('*')):
 for relative,key in [('var/lib/meshstrata-node/setup/material.json','private'),('var/lib/meshstrata-node/identity/management-identity.json','key_der')]:
  p=root/relative
  if p.exists():secrets.append(load(p)[key].encode())
 for p in root.rglob('*input*'):
  if p.is_file()and p.stat().st_size<256<<10:
   try:
    v=load(p).get('enrollment_token')
    if v:secrets.append(v.encode())
   except (ValueError,AttributeError):pass
patterns=[]
for b in secrets:
 if b:patterns.extend([b,base64.b64encode(b),b.hex().encode()])
logs=set(run.rglob('*.log'));findings=[str(p.relative_to(run))for p in logs if p.is_file()and any(b in p.read_bytes()for b in patterns)];assert not findings
for name in ('ubuntu','alpine'):
 marker=run/(name+'-root/.b16s-cgroup');assert not Path(marker.read_text().strip()).exists()
rootpaths={str(run/(n+'-root'))for n in ('ubuntu','alpine')};live=[]
for p in Path('/proc').iterdir():
 if not p.name.isdigit():continue
 try:
  if os.readlink(p/'root')in rootpaths:live.append(p.name)
 except OSError:pass
assert not live
production=load(run/'reused-source-proof.json');assert all(v['all_production_and_test_source_match']for v in production.values())
checks=[e['step']for e in prefix['events']if 'same_signed_rc_installer'in e['step']]+[e['step']for e in completed['events']if e['step'].startswith('ubuntu_')]+[e['step']for e in final['events']]
files=['candidate.json','environment-prepared.json','environment-running.json','environment-resumed.json','teardown.json','fixture-reset.json','reused-source-proof.json','test1/result.json','test2/result.json','test2/config-recheck.json','test3/result.json','test3/events.json'];files += [str(p.relative_to(run))for p in run.glob('test*/result.json')]+[str(p.relative_to(run))for p in finaldir.glob('*readonly-mount-restore.json')]+[str((finaldir/'events.json').relative_to(run))];digests={f:sha(run/f)for f in files if(run/f).exists()}
e=dict(result='pass_local_formal_service_increment',candidate_archive_sha256=h['archive_sha256'],candidate_manifest_sha256=h['manifest_sha256'],source_digest=h['source_digest'],build_commit=h['build_commit'],roles=h['roles'],templates=h['templates'],versions=final['versions'],signed_verification=h['verified_receipt'],production_trust=False,
 recommendation='B16 candidate can replace RC4 as local recommended package for the exercised scope, with same-fingerprint assembly recovery smoke separately passed; retain RC4 and its original evidence; not full remote/platform/production signoff',
 checks=checks,first_product_blocker=None,proofs=final['proofs'],actual_events=final['events'],ubuntu_completed_prefix_events=[e for e in completed['events']if e['step'].startswith('ubuntu_')],
 prefix_map=dict(test1='failed own /proc path matcher after successful Ubuntu install and health; state preserved',test2='same candidate fresh formal installations on both init platforms, real report/apply/current ready; stopped at rapid Ubuntu restart load refusal',test3='same Controller and installed identities resumed, no reinstall; Ubuntu rate-respecting rotation, idle expiry and real ENOSPC same-PID recovery passed; readonly recovery fixture stopped',test4='experimental per-unit rw restore assertion failed; all original results retained',final_run=finaldir.name,final_scope='same identities; Ubuntu ordinary readonly recovery, complete Alpine tests and Controller rotation; no reinstall'),
 first_breakpoints=[dict(run='test1',step=first['failure']['first_step'],cause='fixture compared host /proc exe with chroot-internal /opt prefix; fixed with own-root prefix and char-device fd verification'),dict(run='test2',step=prefix['failure']['first_step'],cause='systemctl rejected rapid restarts; actual binaries/config rechecked valid; template limit5/60s and tight loop support rate-limit explanation, original manager stderr was not captured so precise original refusal cannot be reconstructed',resolution='same signed unit, no overrides/reset of safety counter; normal restarts at >=15.2s passed in test3; future failures save manager diagnostics'),dict(run='test3/test4',step='readonly Ubuntu log volume fixture recovery',cause='fixture initially required same-PID recovery after remounting only parent namespace; experimental all-mount rw assertion also stopped',resolution='retain original failures; explicitly capture mount/health states and exercise ordinary systemd service restart after rw restoration; OpenRC validates same-PID recovery')],
 policies=dict(default=dict(file_bytes=5242880,files=4,total_bytes=20971520,retention_seconds=604800),restricted_agent=dict(file_bytes=256,files=3,total_bytes=768),pressure_agent=dict(file_bytes=16384,files=2,total_bytes=32768),restricted_controller=dict(file_bytes=512,files=3,total_bytes=1536)),
 scope=dict(controller='ordinary signed production CLI and actual exe hash; no new Controller unit',agent='actual signed installer and standard systemd/OpenRC services dedicated UID, actual exe/template hashes; fd1/fd2 character device1:3',ubuntu='24.04.3/systemd255.4',alpine='3.22.2/OpenRC0.62.6, no OpenSSL',network='own loopback-only namespace; normal authenticated control/report/apply/current observation, no business forwarding claim this round',kernel='shared host, no VM/T04',real_faults='only64KiB log tmpfs, 4096B explicitly labeled fixture seed, bounded filler until actual ENOSPC; log-only readonly EROFS; Ubuntu ordinary unit restart recovery and OpenRC same-PID recovery; DB/identity volume unaffected',warning_trigger='temporarily chmod000 only own installed Mihomo while Agent stays up; ordinary Controller Observe gets real EACCES and production WARN; restore mode and verify bytes, then successful normal Observe',time='real one-second idle retention; no host clock changes or new fake clock; seven-day boundary reused from matching B16 writer tests'),
 reused_b16_proof=dict(production_and_test_sources_match_signed_candidate=True,details=production,checks=['40MiB/default20MiB cap','full7-day and rollback using injected writer clock','concurrent/partial ENOSPC injection and OS RLIMIT_FSIZE tests','managed locked Mihomo stdout/stderr and silent mode'],not_reexecuted=True,log_sha256={name:sha(ROOT/'.local/b16'/name)for name in ('final-local-check.log','kernel-sink.log','live3/result.json')if(ROOT/'.local/b16'/name).exists()}),
 assembly_recovery=dict(source='separate package owner handoff; not this service test',status=latest['assembly_recovery_smoke'],same_archive_sha256=latest['archive_sha256'],handoff_sha256=sha(ROOT/'.local/b16-rc-handoff.json'),checks=latest.get('assembly_checks'),evidence=latest.get('assembly_evidence')),
 seconds=dict(test1=first['seconds'],test2=prefix['seconds'],test3=completed['seconds'],final_run=finaldir.name,final_seconds=final['seconds'],definition='harness wall seconds, separate attempts; include deliberate systemd pacing, exclude preparation/approval intervals; no human installation SLA'),
 host_disk=dict(before=final['host_disk_free_before'],after=final['host_disk_free_after'],no_host_full_test=True),
 cleanup=dict(all_owned_namespace_processes_absent=True,owned_cgroups_absent=True,normal_service_stop=True,controller_processes_stopped=final['all_owned_cli_processes_stopped'],teardown=load(run/'teardown.json'),private_log_files=len(logs),secret_patterns=len(patterns),findings=findings,rc4_files_unchanged={str(p):v for p,v in old_files.items()}),
 private_evidence_root=str(run),private_evidence_sha256=digests)
(source/'evidence.json').write_text(json.dumps(e,ensure_ascii=False,indent=2)+'\n')
(ROOT/'.local/b16-service-acceptance.json').write_text(json.dumps(dict(result=e['result'],candidate_archive_sha256=h['archive_sha256'],report=str(source/'RESULT.md'),evidence=str(source/'evidence.json'),first_product_blocker=None,resources_stopped=True,can_replace_rc4_for_local_scope=True,report_sha256=sha(source/'RESULT.md'),evidence_sha256=sha(source/'evidence.json')),ensure_ascii=False,indent=2)+'\n')
print('B16 local formal-service evidence published; RC4 pins unchanged; owned resources absent; private log scan clear')
