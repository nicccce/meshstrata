#!/usr/bin/env python3
"""Independent relocated readonly medium verification and two small pre-write refusals."""
import argparse,hashlib,json,os,pathlib,re,stat,subprocess,sys,tempfile,time,traceback,tarfile,signal
sys.dont_write_bytecode=True
ROOT=pathlib.Path(__file__).resolve().parents[3]
def sha(p):
 with pathlib.Path(p).open('rb')as f:return hashlib.file_digest(f,'sha256').hexdigest()
def inventory(root):
 out={}
 for p in sorted(root.rglob('*')):
  s=p.lstat();assert stat.S_ISREG(s.st_mode)or stat.S_ISDIR(s.st_mode),'unexpected media link/special file'
  if p.is_file():out[str(p.relative_to(root))]=dict(sha256=sha(p),bytes=s.st_size,mode=stat.S_IMODE(s.st_mode),uid=s.st_uid,gid=s.st_gid)
 return out
def write(p,v):p.write_text(json.dumps(v,indent=2)+'\n');p.chmod(0o600)
a=argparse.ArgumentParser();a.add_argument('--contract',type=pathlib.Path,default=ROOT/'.local/offline-media-contract.json');a.add_argument('--run',type=pathlib.Path,required=True);a.add_argument('--reuse-negative',type=pathlib.Path);args=a.parse_args();contract=json.loads(args.contract.read_text());status=contract['status']
if not(status=='ready'or status.startswith('ready_')or status.startswith('candidate_ready')):print(json.dumps(dict(status='waiting_for_ready_contract',actual=status)));raise SystemExit(3)
run=args.run.resolve();assert run.parent==ROOT/'.local/coremedia'and not run.exists();run.mkdir(mode=0o700,parents=True);ram=pathlib.Path(tempfile.mkdtemp(prefix='meshstrata-coremedia-',dir='/tmp'));ram.chmod(0o700);owner=dict(purpose='independent relocated offline medium readonly acceptance',ram=str(ram),run=str(run));write(run/'owner.json',owner);(ram/'owner.json').write_bytes((run/'owner.json').read_bytes());write(run/'contract.json',contract);pins=json.loads(pathlib.Path(__file__).with_name('approved-pins.json').read_text());write(run/'approved-pins.json',pins);media=pathlib.Path(contract.get('directory')or contract.get('media_directory')or contract['planned_destination']).resolve();result='fail';phase='independent_input_and_entry_pins';proof={};failure=None;started=time.monotonic();isolation_process=None
try:
 for label in('b16','controller','service'):
  assert sha(contract['inputs'][label]['path'])==pins['archives'][label],'prior archive pin mismatch'
 assert sha(media/'media.sh')==pins['reviewed_media_entry_sha256']==sha(ROOT/'scripts/release/offline-media/media.sh'),'entry differs from independently reviewed source'
 # Derive the unsigned transport inventory from independently pinned archives and reviewed sources.
 guide_sha=sha(ROOT/'documents/deployment/OFFLINE-MEDIA.md');tops={'b16':'meshstrata-b16-local-rc1','controller':'controller-egress-recovery-v1','service':'egress-service-profile-v1'};expected={}
 for label,top in tops.items():
  with tarfile.open(contract['inputs'][label]['path'],'r:gz')as archive:
   for member in archive.getmembers():
    if member.isfile():
     with archive.extractfile(member)as stream:expected['releases/'+member.name]=hashlib.file_digest(stream,'sha256').hexdigest()
 metadata=dict(contract='meshstrata.offline-media.v1',profile=pins['profile'],status='local_rc',os='linux',architecture='amd64',new_signature=False,archives=[dict(directory='releases/'+top,source_archive_sha256=pins['archives'][label])for label,top in tops.items()],roles=dict(controller='releases/controller-egress-recovery-v1/meshstrata-controller',agent='releases/meshstrata-b16-local-rc1/roles/node/meshstrata-agent',installer='releases/meshstrata-b16-local-rc1/roles/node/meshstrata-installer',recovery='releases/meshstrata-b16-local-rc1/roles/recovery/meshstrata-recovery'),entry_sha256=pins['reviewed_media_entry_sha256'],guide_sha256=guide_sha)
 metadata_sha=hashlib.sha256((json.dumps(metadata,ensure_ascii=False,sort_keys=True,indent=2)+'\n').encode()).hexdigest();expected.update({'media.sh':pins['reviewed_media_entry_sha256'],'开始使用.md':guide_sha,'MEDIA.json':metadata_sha});checksums_sha=hashlib.sha256(''.join(expected[name]+'  '+name+'\n'for name in sorted(expected)).encode()).hexdigest();expected['SHA256SUMS']=checksums_sha;assert contract['media_json_sha256']==metadata_sha and contract['checksums_sha256']==checksums_sha;proof['independently_derived_transport']=dict(media_json_sha256=metadata_sha,checksums_sha256=checksums_sha,guide_sha256=guide_sha);before=inventory(media);assert {k:v['sha256']for k,v in before.items()}==expected,'actual medium differs from independently derived source corpus';write(run/'media-before.json',before);proof['media_before_digest']=sha(run/'media-before.json');proof['files']=len(before);proof['bytes']=sum(x['bytes']for x in before.values());proof['entry_sha256']=sha(media/'media.sh');proof['guide_sha256']=sha(media/'开始使用.md');proof['contract_sha256']=sha(args.contract);proof['no_archives_duplicated']=not any(v['sha256']in pins['archives'].values()for v in before.values());assert proof['no_archives_duplicated'];assert os.statvfs(run).f_bavail*os.statvfs(run).f_frsize>=128<<20
 phase='relocated_Alpine_readonly_verify';root=ram/'target-root';root.mkdir(mode=0o755);root.chmod(0o755);(root/'.owner').write_text(str(run));scratch=run/'scratch-target';scratch.mkdir(mode=0o700);out=run/'target-output';out.mkdir(mode=0o700);mount_name='/media/qa-relocated-volume';script=run/'target.sh';script.write_text('''#!/bin/sh
set -u
: > /dev/null || exit 90
for p in /root/meshstrata /tmp/meshstrata-egress-deploy-delivery /root/.codex /candidate /controller-delta /addon; do
 [ ! -e "$p" ] || exit 91
done
printf 'hidden_inputs=1\\n' > /qa-out/isolation-proof
grep ' /media/qa-relocated-volume ' /proc/mounts > /qa-out/media-mount
cat /etc/os-release > /qa-out/os-release
cat /proc/net/route > /qa-out/routes
cat /proc/1/status > /qa-out/pid1-status
readlink /proc/self/ns/net > /qa-out/net-ns
for tool in python3 openssl node go; do command -v "$tool" && exit 92; done
cd "'''+mount_name+'''" || exit 93
actual=$(sha256sum media.sh) || exit 94
[ "${actual%% *}" = "'''+pins['reviewed_media_entry_sha256']+'''" ] || exit 95
actual=$(sha256sum SHA256SUMS) || exit 96
[ "${actual%% *}" = "'''+checksums_sha+'''" ] || exit 97
sh ./media.sh verify > /qa-out/formal.stdout 2> /qa-out/formal.stderr
result=$?
printf '%s\\n' "$result" > /qa-out/exit
exit "$result"
''');script.chmod(0o600);desc=dict(run=str(run),root=str(root),media=str(media),scratch=str(scratch),mount_name=mount_name,output=str(out),script=str(script),pins=str(run/'approved-pins.json'));write(run/'target-desc.json',desc);host_ns=os.readlink('/proc/self/ns/net');t=time.monotonic()
 cmd=['strace','-ff','-qq','-e','trace=network','-o',str(run/'network'),'unshare','--mount','--pid','--fork','--net','--uts','--ipc','--kill-child=KILL','python3','-B',str(pathlib.Path(__file__).with_name('isolate.py')),str(run/'target-desc.json')]
 with(run/'isolation.stdout').open('wb')as sout,(run/'isolation.stderr').open('wb')as serr:
  isolation_process=subprocess.Popen(cmd,stdin=subprocess.DEVNULL,stdout=sout,stderr=serr,start_new_session=True)
  try:code=isolation_process.wait(timeout=120)
  except subprocess.TimeoutExpired:
   os.killpg(isolation_process.pid,signal.SIGKILL);isolation_process.wait(timeout=10);raise
  v=subprocess.CompletedProcess(cmd,code)
 raw=(out/'formal.stdout').read_bytes()if(out/'formal.stdout').exists()else b'';error=(out/'formal.stderr').read_text()if(out/'formal.stderr').exists()else'';proof['target']=dict(exit=v.returncode,seconds=time.monotonic()-t,success_marker=b'OFFLINE_MEDIA_VERIFIED profile=b16-egress-controller-v1'in raw,net_namespace_distinct=(out/'net-ns').read_text().strip()!=host_ns if(out/'net-ns').exists()else False,error_codes=sorted(set(re.findall(r'(?:OFFLINE_MEDIA|B17)_[A-Z_]+',error))));write(run/'target-result.json',proof['target']);proof['target']['network_connect_calls']=sum(len(re.findall(r'\bconnect\(',p.read_text()))for p in run.glob('network.*'));proof['target']['network_trace_files']=len(list(run.glob('network.*')));pid_status=(out/'pid1-status').read_text()if(out/'pid1-status').exists()else'';proof['target']['capabilities_zero']='CapEff:\t0000000000000000'in pid_status;proof['target']['original_inputs_hidden']=(out/'isolation-proof').exists();mount_line=(out/'media-mount').read_text().strip()if(out/'media-mount').exists()else'';proof['target']['media_mount_readonly']=bool(mount_line)and'ro'in mount_line.split()[3].split(',');proof['target']['route_entries']=max(0,len((out/'routes').read_text().splitlines())-1)if(out/'routes').exists()else None
 if v.returncode or not proof['target']['success_marker']:failure=dict(first_step=phase,type='formal_verify_refused'if(out/'exit').exists()else'fixture_setup_error',exit=v.returncode,error_codes=proof['target']['error_codes']);write(ROOT/'.local/offline-media-qa.json',dict(status='first_breakpoint',failure=failure,private_output=str(run),reproduce='same prepared medium, readonly bind at /media/qa-relocated-volume inside isolated Alpine; sh ./media.sh verify',error_tail=error[-600:]));
 phase='maintenance_prewrite_negative';entry=ROOT/'scripts/release/prepare-offline-media.py';proof['maintenance_entry_sha256']=sha(entry)
 if args.reuse_negative:
  prior=args.reuse_negative.resolve();assert prior.parent==ROOT/'.local/coremedia'and prior!=run;previous=json.loads((prior/'result.json').read_text());old=previous['proof'];assert old['contract_sha256']==proof['contract_sha256']and old['media_before_digest']==proof['media_before_digest']and old['maintenance_entry_sha256']==proof['maintenance_entry_sha256'];assert old['wrong_archive_existing_output']['code']=='INPUT_ARCHIVE_UNTRUSTED'and old['wrong_archive_existing_output']['original_medium_unchanged'];proof['wrong_archive_existing_output']=dict(old['wrong_archive_existing_output'],reused_private_run=prior.name)
 else:
  common=['python3','-B',str(entry),'--b16-archive',contract['inputs']['b16']['path'],'--controller-archive',contract['inputs']['controller']['path'],'--service-archive',contract['inputs']['service']['path']];bad=list(common);bad[bad.index('--controller-archive')+1]=contract['inputs']['b16']['path'];stages=set(media.parent.glob('.offline-media-stage-*'));t=time.monotonic();v=subprocess.run(bad+['--destination',str(media)],capture_output=True,timeout=45);(run/'wrong-archive.stdout').write_bytes(v.stdout);(run/'wrong-archive.stderr').write_bytes(v.stderr);assert v.returncode!=0 and b'INPUT_ARCHIVE_UNTRUSTED'in v.stderr and set(media.parent.glob('.offline-media-stage-*'))==stages;assert inventory(media)==before;proof['wrong_archive_existing_output']=dict(exit=v.returncode,code='INPUT_ARCHIVE_UNTRUSTED',signed_wrong_role_archive_reused_without_copy=True,existing_healthy_destination=True,original_medium_unchanged=True,no_stage_created=True,seconds=time.monotonic()-t);proof['original_medium_unchanged']=True
 assert inventory(media)==before;proof['original_medium_unchanged']=True
 if failure is None:
  assert proof['target']['net_namespace_distinct']and proof['target']['capabilities_zero']and proof['target']['network_connect_calls']==0 and proof['target']['route_entries']==0 and proof['target']['original_inputs_hidden']and proof['target']['media_mount_readonly'];result='pass';phase='complete'
except BaseException as e:
 if failure is None:failure=dict(first_step=phase,type=type(e).__name__)
 (run/'private-traceback.txt').write_text(traceback.format_exc())
finally:
 proof['isolation_process_exited']=isolation_process is None or isolation_process.poll()is not None;proof['scratch_leftovers']=[p.name for p in(run/'scratch-target').iterdir()]if(run/'scratch-target').exists()else[];write(run/'result.json',dict(result=result,phase=phase,failure=failure,proof=proof,seconds=time.monotonic()-started));write(ROOT/'.local/offline-media-qa.json',dict(status='pass'if result=='pass'else'first_breakpoint',failure=failure,private_output=str(run),proof=proof));print(json.dumps(dict(result=result,phase=phase,failure=failure)))
raise SystemExit(0 if result=='pass'else 1)
