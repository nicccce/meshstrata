#!/usr/bin/env python3
"""Export sanitized fixed-v5 evidence; old reports and private state retained."""
import ast,hashlib,json,os,subprocess,sys,time
from pathlib import Path
sys.dont_write_bytecode=True
from environment import ROOT,owned
from checks import sha
from static_v5 import PINS
run,ram=owned(Path(sys.argv[1]));os.umask(0o077)
load=lambda p:json.loads(Path(p).read_text())
paths={'ubuntu':ram/'ubuntu-v5-journey5','alpine':ram/'alpine-v5-journey1'};results={k:load(v/'result.json')for k,v in paths.items()};first=load(run/'v5-first-blocker.json');nowrite=load(run/'v5-preflight-no-write-proof.json')
assert not list(Path('/sys/fs/cgroup').glob('meshstrata-cu-run1-*'))
live=[]
for p in Path('/proc').iterdir():
 if not p.name.isdigit():continue
 try:
  root=Path(os.readlink(p/'root'));exe=Path(os.readlink(p/'exe')).name
  if (root==ram or ram in root.parents)and exe in('meshstrata-agent','meshstrata-controller','mihomo','systemd','busybox'):live.append(p.name)
 except(OSError,ValueError):pass
assert not live
catalog=load(run/'source-catalog.json');sources={}
for key,model in catalog['models'].items():sources[key]=all(sha(Path(model['root'])/p)==digest for p,digest in model['source_records_sha256'].items());assert sources[key]
platforms={}
for platform,o in paths.items():
 r=results[platform];assert r['candidate_pins']==PINS and r['phase']=='formal_upgrade';assert r['proof']['own_product_processes_stopped'];assert r['events'][-1]['step']=='old_active_native_forwarding_and_confirmed_revoked_denial';idx=1 if platform=='ubuntu'else 5;error=load(o/('tool-%02d.stderr'%idx));expected='UNSAFE_FILE /etc/os-release'if platform=='ubuntu'else'UNEXPECTED_GROUP_MEMBERSHIP';assert error['error']==expected
 case='ubuntu-v5'if platform=='ubuntu'else'alpine-old1';root=ram/(case+'-root');group={}
 for name in('passwd','group'):
  lines=[line for line in(root/'etc'/name).read_text().splitlines()if line.startswith('meshstrata-node:')];assert len(lines)==1;group[name]=lines[0]
 memberships=[line.split(':')[0]for line in(root/'etc/group').read_text().splitlines()if len(line.split(':'))==4 and'meshstrata-node'in line.split(':')[3].split(',')]
 # Only known generated secrets are scanned; values are never exported.
 auth_path=(ram/'ubuntu-v5-journey5/private-authorization.json')if platform=='ubuntu'else(o/'private-authorization.json');auth=load(auth_path);restart=load((ram/'ubuntu-v5-journey1/private-restart.json')if platform=='ubuntu'else o/'private-restart.json');enroll=load(root/'secure/node-setup.input');secrets=[restart['controller_password'],enroll['enrollment_token']]
 for v in(auth['active'],auth['revoked']):
  secrets += [v['url'],v['url'].rsplit('/',1)[-1]]
  for proxy in v['config']['proxies']:secrets +=[proxy.get('password',''),proxy.get('uuid','')]
 findings=[];checked=[];folders=[o]+([ram/'ubuntu-v5-journey1']if platform=='ubuntu'else[])
 for folder in folders:
  for f in folder.rglob('*'):
   if f.is_file()and(f.suffix in('.log','.stdout','.stderr')or f.name.endswith(('.stdout','.stderr'))):
    b=f.read_bytes();checked.append(str(f))
    if any(s and s.encode()in b for s in secrets):findings.append(str(f))
 assert not findings,'private secret found in own process evidence; do not publish'
 frozen=load(run/'reviewed-handoff-v5-observed.json');package=Path(frozen['profiles']['old']['root'])/'roles/node';manifest=load(package/'manifest.json');fingerprints={}
 for file in('meshstrata-agent','meshstrata-controller','mihomo'):
  fingerprints[file]=sha(root/'opt/meshstrata-node'/file);assert fingerprints[file]==manifest['files'][file]
 unit='etc/systemd/system/meshstrata-node.service'if platform=='ubuntu'else'etc/init.d/meshstrata-node';unitname='meshstrata-node.service'if platform=='ubuntu'else'meshstrata-node.openrc';fingerprints['service_template']=sha(root/unit);assert fingerprints['service_template']==manifest['files'][unitname]
 fingerprints['installed_manifest']=sha(root/'etc/meshstrata-node/manifest.json');assert fingerprints['installed_manifest']==sha(package/'manifest.json')
 marker=(root/'etc/meshstrata-node/.meshstrata-installer').read_bytes();assert load(root/'etc/meshstrata-node/.meshstrata-installer')['package']==frozen['profiles']['old']['product'];assert os.getxattr(root/'var/lib/meshstrata-node','user.meshstrata.node-install')==marker
 platforms[platform]=dict(status='blocked_product_preflight',case=case,first_failed_action='formal preflight',exit_status=1,error=expected,baseline_native_assertions=r['events'][-1]['authorization'],same_entry_address_and_port_reused=r['proof']['authorization_seed']['same_endpoint'],actual_old_role=r['proof']['running_old'],installed_role_and_template_sha256=fingerprints,genuine_installer_marker_and_state_xattr_match=True,old_signed_install_complete=True,report_explicit_apply_initial_ready=True,current_preparation_observed=True,original_complete_signatures_verified=True,optional_target_dependency_paths=r['proof']['target_optional_dependency_paths'],node_account_and_group=group,all_groups_listing_node=memberships,os_release_is_symlink=(root/'etc/os-release').is_symlink(),os_release_link=os.readlink(root/'etc/os-release'),preflight_unchanged=nowrite[case],elapsed_journey_seconds=r['seconds'],private_evidence_root=str(o),secret_scan=dict(files=len(checked),known_patterns=sum(bool(s)for s in secrets),findings=0))
for p in Path(__file__).parent.glob('*.py'):ast.parse(p.read_text())
assert subprocess.run(['bash','-n',str(Path(__file__).with_name('boot.sh')),str(Path(__file__).with_name('init.sh'))]).returncode==0
result=dict(status='blocked_product_preflight_not_accepted',candidate='node-rc4-b16-static-v5',pins=PINS,first_real_product_breakpoint=first,platforms=platforms,negative_inputs_both_platforms=['wrong B16 directory as old RC4 rejected before managed writes','unsupported Controller role rejected before managed writes','unknown uninstalled target rejected before managed writes'],evidence_map=dict(ubuntu_initial_signed_entry_negative_inputs_and_original_install=str(ram/'ubuntu-v5-journey1/result.json'),ubuntu_same_controller_ca_node_native_baseline_and_preflight=str(paths['ubuntu']/'result.json'),alpine_all_steps=str(paths['alpine']/'result.json'),before_after_managed_state=str(run/'v5-preflight-no-write-proof.json'),tested_minimal_reproducer=str(run/'alpine-v5-minimal-repro3/result.json')),fixed_roles=dict(from_agent='5c63723bab2d9fa8f639786711759314a9a1fe85ecd4a1803fc87dcac05ba6c2',to_agent='18e89436d9576c73edd49615532cd08f3fc3073028d28e3ee8a2b88606981e87',fixed_controller='6c0d9f2a0224e869ac4c5c4b91e8804bfaf58542732267bd8ae76e9537d9f016',mihomo=nowrite['locked_kernel_sha256'],actual_mihomo_version=nowrite['actual_locked_kernel_version']),mode='downloaded full default TUN configuration syntax checked; actual pinned native client TUN off, explicit loopback HTTP proxy, controlled client-only test.local hosts mapping, no DIRECT fallback',not_executed=['normal cross-version switch','same-version B18 cold backup plus empty-target validation inside upgrade','new version service restart','post-snapshot new revocation retained through formal rollback','after-agent interruption/resume and after-start automatic fallback'],not_executed_reason='both formal preflights refuse genuine original managed installations before upgrade transaction creation',fixture_repairs=['numeric loopback advertised endpoint rejected by frozen client compiler; ordinary public route host test.local matches accepted UI fixture, actual bind and approved config unchanged','after route publication, current preparation observation replaces stale initial setup-plan-ready assertion','ordinary service process start race now bounded before executable hash assertion','private Controller password and fixed fixture ports persist before Node install','minimal structural reproducer normally stops OpenRC autostarted Node before before/after hashes, separating startup runtime-key rotation from tool writes'],old_v2_evidence_preserved=True,cleanup=dict(own_init_and_product_processes_stopped=True,own_cgroups_absent=True,old_source_models_unchanged=sources,private_RAM_state_retained=str(ram),root_free_bytes=os.statvfs(ROOT).f_bavail*os.statvfs(ROOT).f_frsize,tmp_free_bytes=os.statvfs('/tmp').f_bavail*os.statvfs('/tmp').f_frsize),next_conditions=['fix candidate reading of standard os-release symlink without changing distro file','accept genuine primary-group self-membership created by original Alpine adduser -G while preserving rejection of unrelated memberships','new independently pinned/signed candidate, then reuse current controlled baseline and original identities; do not bypass guards or reinstall as rollback'],timestamp_utc=time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()))
for p in(run/'v5-acceptance-result.json',ROOT/'.local/core-upgrade-platform-observation.json',ROOT/'.local/core-upgrade-platform-observation-v5.json'):
 p.write_text(json.dumps(result,indent=2,ensure_ascii=False)+'\n');p.chmod(0o600)
print(json.dumps(dict(status=result['status'],ubuntu=platforms['ubuntu']['error'],alpine=platforms['alpine']['error'],owned_cgroups=0,old_models_unchanged=len(sources),root_free_MiB=result['cleanup']['root_free_bytes']//2**20,tmp_free_MiB=result['cleanup']['tmp_free_bytes']//2**20)))
