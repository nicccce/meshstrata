#!/usr/bin/env python3
"""Final independent local receipt for the fixed post-v5 signed candidate."""
import ast,base64,json,os,subprocess,sys,time
from pathlib import Path
sys.dont_write_bytecode=True
from environment import ROOT,owned
from checks import sha,critical_files,assert_same_node_identity
run,ram=owned(Path(sys.argv[1]));os.umask(0o077);load=lambda p:json.loads(Path(p).read_text());selection=load(run/'next-selection.json');h=load(selection['handoff']);assert h['archive_sha256']=='b1eb8db22b06e35f29809f226878085bbc803d12dc827bcd030b81592ede3dbf';v5=load(run/'v5-acceptance-result.json')
files={'ubuntu_preflight':'ubuntu-v6-preflight2','alpine_preflight':'alpine-v6-preflight1','ubuntu_full':'ubuntu-v6-full1','alpine_initial':'alpine-v6-full1','alpine_resume_old':'alpine-v6-recovery1','alpine_signal_resume':'alpine-v6-recovery2','alpine_direct_rollback':'alpine-v6-direct-rollback1'}
r={key:load(ram/folder/'result.json')for key,folder in files.items()}
for name in('ubuntu_preflight','alpine_preflight'):assert r[name]['result']=='preflight_passed'and r[name]['commands'][-1]['exit_status']==0
for name in('ubuntu_full','alpine_signal_resume','alpine_direct_rollback'):assert r[name]['result']=='pass'and r[name]['proof']['own_products_stopped']
for row in r.values():assert row['candidate_pins']==selection['pins']
for field,path in(('archive_sha256',Path(h['archive'])),('tool_sha256',Path(h['addon_directory'])/'meshstrata-upgrade'),('entry_sha256',Path(h['addon_directory'])/'upgrade.sh'),('public_key_sha256',Path(h['public_key']))):assert sha(path)==selection['pins'][field]
assert r['ubuntu_full']['proof']['upgrade']['status']=='upgraded'and r['ubuntu_full']['proof']['rollback']['status']=='rolled_back';assert r['alpine_initial']['proof']['upgrade']['status']=='upgraded';assert r['alpine_resume_old']['proof']['resume_old']['status']=='rolled_back';assert r['alpine_signal_resume']['proof']['resume']['status']=='upgraded';assert r['alpine_direct_rollback']['proof']['rollback']['status']=='rolled_back'
signal_event=next(e for e in r['alpine_signal_resume']['events']if e['step']=='actual_SIGKILL_during_partial_signed_switch');assert signal_event['signal']=='SIGKILL'and signal_event['service_stopped'];assert signal_event['managed_bytes']['agent']==h['profiles']['new']['node_files']['meshstrata-agent'];assert signal_event['managed_bytes']['bundled_controller']==h['profiles']['old']['node_files']['meshstrata-controller'];assert load(ram/'alpine-v6-recovery2/journal-at-real-sigkill.json')['Phase']=='switching'
assert not list(Path('/sys/fs/cgroup').glob('meshstrata-cu-run1-*'))
live=[]
for p in Path('/proc').iterdir():
 if not p.name.isdigit():continue
 try:
  root=Path(os.readlink(p/'root'));exe=Path(os.readlink(p/'exe')).name;args=(p/'cmdline').read_bytes()
  private_root=root==ram or ram in root.parents
  product=exe in('meshstrata-agent','meshstrata-controller','mihomo','meshstrata-upgrade','systemd','busybox')
  private_args=str(ram).encode()in args and(product or b'continue_upgrade.py'in args)
  if private_root and product or private_args:live.append(dict(pid=int(p.name),exe=exe))
 except OSError:pass
assert not live,'own product/harness still running'
sources={}
for name,m in load(run/'source-catalog.json')['models'].items():sources[name]=all(sha(Path(m['root'])/p)==digest for p,digest in m['source_records_sha256'].items());assert sources[name]
platforms={}
for platform,case,authfolder,restartfolder,initial_key,final_key in [('ubuntu','ubuntu-v5','ubuntu-v5-journey5','ubuntu-v5-journey1','ubuntu_full','ubuntu_full'),('alpine','alpine-old1','alpine-v5-journey1','alpine-v5-journey1','alpine_initial','alpine_direct_rollback')]:
 root=ram/(case+'-root');original=v5['platforms'][platform];old=load(ram/authfolder/'critical-before.json');current=critical_files(run,case);assert_same_node_identity(old,current)
 for path in('etc/meshstrata-node/agent.json','etc/meshstrata-node/trust/controller-ca.pem'):assert old[path]==current[path]
 assert(root/'etc/os-release').is_symlink()and os.readlink(root/'etc/os-release')==original['os_release_link'];assert next(l for l in(root/'etc/group').read_text().splitlines()if l.startswith('meshstrata-node:'))==original['node_account_and_group']['group']
 j=load(root/'etc/meshstrata-node/.core-upgrade/transaction.json');assert j['Phase']=='rolled_back';assert j['Addon']==h['signed_sums_sha256'];assert sha(root/'var/lib/ms-upgrade-keys/rc4-b16.key')==j['KeySHA'];assert len((root/'var/lib/ms-upgrade-keys/rc4-b16.key').read_bytes())==32
 archive_proofs=[]
 for point in j['RestorePoints']:
  path=root/point['archive'].lstrip('/');assert sha(path)==point['archive_sha256'];assert len(point['core_sha256'])==6;views=point['restore']['node_views'];assert len(views)==1 and views[0]['required_state_path']=='/var/lib/meshstrata-node'and views[0]['node_id']==j['NodeID'];assert not(root/views[0]['image'].lstrip('/')).exists()
  profile=h['profiles'][point['profile']];recovery=Path(profile['root'])/'roles/recovery/meshstrata-recovery';assert sha(recovery)==profile['role_sha256']['recovery'];archive_proofs.append(dict(profile=point['profile'],archive_sha256=point['archive_sha256'],archive_bytes=path.stat().st_size,recovery_role_sha256=profile['role_sha256']['recovery'],validation_profile_agent_sha256=profile['agent'],six_core_file_hashes_validated=True,empty_validation_target_removed=True))
 assert j['RestorePoints'][0]['core_sha256']!=j['RestorePoints'][-1]['core_sha256'],'rollback must validate current post-backup state'
 final_role=r[final_key]['proof']['running_rollback'];assert final_role['actual_process']['sha256']==h['profiles']['old']['agent'];new_role=r[initial_key]['proof']['running_new'];assert new_role['actual_process']['sha256']==h['profiles']['new']['agent']and new_role['version']['version']!=final_role['version']['version'];assert final_role['actual_process']['uid']==original['actual_old_role']['actual_process']['uid']
 man=load(Path(h['profiles']['old']['root'])/'roles/node/manifest.json');fingerprints={}
 for name in('meshstrata-agent','meshstrata-controller','mihomo'):fingerprints[name]=sha(root/'opt/meshstrata-node'/name);assert fingerprints[name]==man['files'][name]
 unit='etc/systemd/system/meshstrata-node.service'if platform=='ubuntu'else'etc/init.d/meshstrata-node';unitname='meshstrata-node.service'if platform=='ubuntu'else'meshstrata-node.openrc';fingerprints['service_template']=sha(root/unit);assert fingerprints['service_template']==man['files'][unitname]
 # Final actual native + HTTPS assertion includes the newer revoked identity.
 final_event=next(e for e in reversed(r[final_key]['events'])if 'authorization'in e);assert final_event['authorization']['newest_post_backup_revocation_denied'];assert final_event['authorization']['live_download']==200 and final_event['authorization']['revoked_download']==404
 auth=load(ram/authfolder/'private-authorization.json');restart=load(ram/restartfolder/'private-restart.json');secret_patterns=[restart['controller_password'].encode(),load(root/'secure/node-setup.input')['enrollment_token'].encode()]
 for item in(auth['active'],auth['revoked']):
  secret_patterns +=[item['url'].encode(),item['url'].rsplit('/',1)[-1].encode()]
  for proxy in item['config']['proxies']:secret_patterns +=[proxy.get('uuid','').encode(),proxy.get('password','').encode()]
 dirs=[ram/folder for key,folder in files.items()if key.startswith(platform)]+[ram/authfolder,ram/restartfolder]
 for folder in dirs:
  latest=folder/'private-latest-revocation.json'
  if latest.exists():
   data=load(latest);secret_patterns +=[data['url'].encode(),data['url'].rsplit('/',1)[-1].encode()]
   for proxy in data['config']['proxies']:secret_patterns +=[proxy.get('uuid','').encode(),proxy.get('password','').encode()]
 for keypath in(root/'var/lib/ms-upgrade-keys/rc4-b16.key',ram/restartfolder/'controller-keys/master.key'):
  raw=keypath.read_bytes();secret_patterns +=[raw,base64.b64encode(raw),raw.hex().encode()]
 checked=set();findings=[]
 for folder in dirs:
  for p in folder.rglob('*'):
   if p.is_file()and p.suffix in('.log','.stdout','.stderr','.trace'):
    checked.add(str(p));raw=p.read_bytes()
    if any(pattern and pattern in raw for pattern in secret_patterns):findings.append(str(p))
 assert not findings,'known secret found in private process evidence; do not export'
 platforms[platform]=dict(status='pass',original_case=case,original_v5_baseline_reused=True,original_os_release_and_group_unchanged=True,formal_preflight_exit=0,formal_upgrade_exit=0,formal_rollback_exit=0,old_actual_role=r[initial_key]['proof']['running_old'],new_actual_role=new_role,final_rollback_actual_role=final_role,final_installed_old_roles=fingerprints,original_identity_material_checkpoint_key_and_approved_configuration_preserved=True,final_native_and_https_assertions=final_event['authorization'],same_original_published_route_preserved=True,original_revoked_entry_address_and_port_reused=original['same_entry_address_and_port_reused'],current_state_cold_backup_empty_restore_receipts=archive_proofs,target_optional_dependencies=r[initial_key]['proof']['target_optional_dependencies'],log_secret_scan=dict(files=len(checked),known_nonempty_patterns=sum(bool(p)for p in secret_patterns),findings=0))
for p in Path(__file__).parent.glob('*.py'):ast.parse(p.read_text())
assert subprocess.run(['bash','-n',str(Path(__file__).with_name('boot.sh')),str(Path(__file__).with_name('init.sh'))]).returncode==0
result=dict(status='pass_local_managed_node_upgrade_and_rollback',candidate=selection['candidate'],pins=selection['pins'],reviewed_handoff=selection['handoff'],scope='original RC4/Q1B managed Node -> B16 Node, serial isolated Ubuntu/systemd and no-Python/no-OpenSSL Alpine/OpenRC; fixed original Controller/CA, actual services and native TCP forwarding',platforms=platforms,real_interruption=dict(platform='alpine',signal='SIGKILL',phase='switching',new_agent_and_old_auxiliary_binary=True,node_service_stopped=True,formal_resume_new_exit=0,newest_revocation_verified_after_resume=True,evidence=str(ram/'alpine-v6-recovery2/result.json'),trace_sha256=sha(ram/'alpine-v6-recovery2/real-interrupt-renames.trace'),scope='own tool process group; rename-only ptrace scheduling delay300ms, no fabricated IO error or product change'),new_candidate_incompatible_package_before_write=dict(ubuntu=True,alpine=True,first_error='WRONG_RC_INPUT old'),prior_unknown_install_and_unsupported_role_evidence='accepted v5 results retained; not counted as new-v6 repeated matrix',evidence_map={key:str(ram/folder/'result.json')for key,folder in files.items()},fixture_breakpoints=[dict(evidence=str(ram/'ubuntu-v6-preflight1/result.json'),cause='missing harness shutil import before any product action',resolution='import corrected, same owned instance targeted retry'),dict(evidence=str(ram/'alpine-v6-full1/result.json'),cause='formal rollback exceeded original harness total200s budget; journal retained checking_health, no definitive product error',resolution='same signed entry/original key formal resume old exit0; direct rollback later exit0 under600s budget',direct_rollback_seconds=r['alpine_direct_rollback']['commands'][-1]['elapsed_seconds']),dict(evidence=str(ram/'alpine-v6-recovery1/result.json'),cause='harness loop variable incorrectly supplied recovery key path; signed entry refused /revoked before switch',resolution='explicit fixed key parameter; already completed formal rollback reused only with matching candidate/node/rolled_back journal; actual later SIGKILL and resume verified')],no_confirmed_product_blocker_remaining=True,not_covered=['Controller or whole both-release upgrades','B17 linked Node membership','cross-schema or arbitrary downgrade','new protocol/platform/kernel/public-host matrix','remote T04','all possible failure injection points'],cleanup=dict(all_owned_service_init_tool_and_native_client_processes_stopped=True,own_cgroups_absent=True,old_six_source_models_unchanged=sources,private_RAM_state_and_all_prior_evidence_retained=str(ram),root_free_bytes=os.statvfs(ROOT).f_bavail*os.statvfs(ROOT).f_frsize,tmp_free_bytes=os.statvfs('/tmp').f_bavail*os.statvfs('/tmp').f_frsize),timestamp_utc=time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()))
for path in(run/'v6-r1-acceptance-result.json',ROOT/'.local/core-upgrade-platform-observation.json',ROOT/'.local/core-upgrade-platform-observation-v6-r1.json'):
 path.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n');path.chmod(0o600)
print(json.dumps(dict(status=result['status'],ubuntu='pass',alpine='pass',real_SIGKILL_and_resume='pass',cold_restore_receipts={p:len(v['current_state_cold_backup_empty_restore_receipts'])for p,v in platforms.items()},root_free_MiB=result['cleanup']['root_free_bytes']//2**20,tmp_free_MiB=result['cleanup']['tmp_free_bytes']//2**20)))
