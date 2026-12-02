#!/usr/bin/env python3
"""Publish only new B17 result; retain all preparation/failure evidence."""
import base64,hashlib,json,os,re,sys
from pathlib import Path
sys.dont_write_bytecode=True
from environment import ROOT,owned
from support import sha
run=owned(Path(sys.argv[1]));source=Path(__file__).parent;load=lambda p:json.loads(p.read_text());h=load(run/'candidate-accepted.json');rechecked=load(run/'fixed-product-recheck.json');assert rechecked['result']=='pass'and rechecked['archive_sha256']==h['fixed_product']['archive_sha256'];assert h['addon_sha256']=='4f9179499b4180b58c2e01a6619efaeb212488da7af546ce4a6c7bb35264afe1';assert sha(h['addon_archive'])==h['addon_sha256']
records={};manifest={};secrets=[];evidence_files=['fixed-product-recheck.json','candidate-accepted.json','opt-permission-diagnosis.json','environment-prepared.json','space-plan.json','reconstructible-binaries.json','preserved-user-state.json']
for name,probe in [('ubuntu','ubuntu-probe2'),('alpine','alpine-probe1')]:
 root=run/(name+'-root');p=load(run/probe/'result.json');b=load(run/(name+'-both1/result.json'));assert p['result']=='pass_controller_prefix_node_continuation_pending'and b['result']=='pass';assert p['addon_sha256']==b['addon_sha256']==h['addon_sha256']
 state=load(root/'etc/meshstrata-controller/install-state.json');intent=load(root/'etc/meshstrata-controller/.meshstrata-controller-install');assert state['Initialized']and state['NodeInstalled'];assert intent['Product']==h['fixed_product']['node_sha256sums_sha256']and intent['Addon']==h['addon_sha256sums_sha256']
 assert state['ConfigHash']==sha(root/'etc/meshstrata-controller/controller.json');initial=load(run/probe/'resume.json');actualkeys={f.name:sha(f)for f in(root/'etc/meshstrata-controller/keys').iterdir()if f.is_file()};assert actualkeys==initial['keys']
 cfg=load(root/'etc/meshstrata-node/agent.json');assert cfg['control']['node_id']==state['NodeID'];assert cfg['control']['controller_url']==load(run/probe/'private-session.json')['node_origin']
 ctlfile='etc/systemd/system/meshstrata-controller.service'if name=='ubuntu'else'etc/init.d/meshstrata-controller';nodefile='etc/systemd/system/meshstrata-node.service'if name=='ubuntu'else'etc/init.d/meshstrata-node';ctltemplate='meshstrata-controller.service'if name=='ubuntu'else'meshstrata-controller.openrc';nodetemplate='meshstrata-node.service'if name=='ubuntu'else'meshstrata-node.openrc';assert sha(root/ctlfile)==h['templates'][ctltemplate];assert sha(root/nodefile)==sha(Path(h['fixed_product']['directory'])/'roles/node'/nodetemplate)
 browser=load(run/(name+'-both1/browser/result.json'));assert browser['result']=='pass'and not browser['pageErrors']and all(a['status']==200 and a['matches_candidate']for a in browser['assets'])
 snapshots={k:v for k,v in state.items()if k in ('Contract','UID','GID','ConfigHash','Initialized','NodeID','NodeInstalled')}
 manifest[name]=dict(installation_state=snapshots,installation_state_sha256=sha(root/'etc/meshstrata-controller/install-state.json'),intent_contract=intent['Contract'],intent_product_digest=intent['Product'],intent_addon_digest=intent['Addon'],controller_template_sha256=sha(root/ctlfile),node_template_sha256=sha(root/nodefile),controller_keys_unchanged_since_prefix=True,node_identity_file_sha256_after=sha(root/'var/lib/meshstrata-node/identity/management-identity.json'))
 records[name]=dict(controller_only=p,both=b,browser=browser)
 for file in [probe+'/result.json',probe+'/events.json',name+'-both1/result.json',name+'-both1/events.json',name+'-both1/browser/result.json']:evidence_files.append(file)
 for n in ['var/lib/meshstrata-node/identity/management-identity.json','var/lib/meshstrata-node/setup/material.json']:
  d=load(root/n);secrets.extend(d[k].encode()for k in ('key_der','private')if k in d)
 for folder in ['etc/meshstrata-controller/keys','var/lib/meshstrata-node/runtime']:
  for file in(root/folder).glob('*.key'):
   if file.is_file():secrets.append(file.read_bytes())
 for file in [root/'etc/meshstrata-controller/keys/web-key.pem']:
  secrets.append(file.read_bytes())
 cg=Path((root/'.b17s-cgroup').read_text().strip());assert not cg.exists()
 old=load(run/'environment-prepared.json')[name]
 for rel,digest in old['source_file_sha256'].items():assert sha(Path(old['source'])/rel)==digest
for file in run.glob('*-probe*/private-session.json'):secrets.append(load(file)['password'].encode())
for file in run.glob('*-both*/browser/secrets.json'):secrets.extend(base64.b64decode(s)for s in load(file)['values'])
for file in run.glob('*-probe*/test-tls/*.key'):secrets.append(file.read_bytes())
patterns=[]
for b in secrets:
 if b:
  patterns.extend([b,base64.b64encode(b),b.hex().encode()])
  if b'PRIVATE KEY-----'in b:
   body=b''.join(line for line in b.splitlines()if not line.startswith(b'-----'));patterns.append(body)
logs=set(run.rglob('*.log'));findings=[str(p.relative_to(run))for p in logs if p.is_file()and any(s in p.read_bytes()for s in patterns)];assert not findings,'secret value in private log'
roots={str(run/(n+'-root'))for n in ('ubuntu','alpine')}
for p in Path('/proc').iterdir():
 if not p.name.isdigit():continue
 try:assert os.readlink(p/'root')not in roots,'own root process survived'
 except OSError:pass
reclaim=load(run/'reconstructible-binaries.json');assert reclaim['result']=='pass'and reclaim['free_after']>=128<<20
preserved=load(run/'preserved-user-state.json')
for rel,info in preserved.items():assert sha(run/rel)==info['sha256']
old=load(ROOT/'.local/localrc-delivery/REVIEW-PINS.json');assert sha(old['archive'])==old['archive_sha256'];assert sha(Path(old['directory'])/'RC.json')==old['rc_index_sha256']
for p in run.glob('*-teardown-*.json'):evidence_files.append(str(p.relative_to(run)))
e=dict(result='pass_B17_local_platform_roles',date='2026-12-01 Asia/Shanghai',first_product_breakpoint=None,
 candidate=dict(addon_archive_sha256=h['addon_sha256'],addon_manifest_sha256=h['addon_manifest_sha256'],addon_sha256sums_sha256=h['addon_sha256sums_sha256'],addon_public_key_sha256=h['addon_public_key_sha256'],service_tool_sha256=h['service_tool_sha256'],bootstrap_sha256=h['bootstrap_sha256'],source_digest=h['source_digest'],fixed_product=h['fixed_product'],verification_receipt=h['verification_receipt'],controller_templates=h['templates'],production_trust=False),
 applicability='B17 Controller-service-v1 signed addon + the exact B16 local RC1 pair; local controller-only and BOTH role behavior accepted. B16 archive/RC4/node-only evidence unchanged. No automatic upgrade, restored-directory adoption, remote/T04, backup matrix or forwarding signoff from this test.',
 matrix=records,actual_manifests=manifest,
 controller_only_checks=['actual dedicated init service/executable/template/manifest UID','normal CA/SAN-validated HTTPS admin login and health','ordinary service restart preserves admin, ordinary persisted node record, CA/master/leaf keys and configuration','identical install command reuses initialized admin without password, keys preserved'],
 both_checks=['controller-only installation reused as first-stage Controller prefix; official both without Node input returns exit3 node_setup_required','normal real production UI creates/approves exact current node plan and downloads restricted input','unchanged0600 file transferred and passed to signed addon/frozen B16 Installer, then real report followed by explicit apply/current observation','distinct non-root Controller/Agent UIDs, separate units and exact executable hashes','repeat BOTH with no admin or node input preserves healthy Agent PID and identity','stop Controller keeps same Agent PID and local health; restart Controller yields authenticated reconnect without Agent identity change','stop Agent keeps same Controller PID, HTTPS/admin and health; restore Agent gives original identity online/current ready'],
 environment=dict(ubuntu='24.04.3/systemd255.4',alpine='3.22.2/OpenRC0.62.6 no OpenSSL',isolation='serial platforms; own PID/mount/net/cgroup/UTS/IPC, same host kernel; shared readonly distro static trees, independent writable etc/var/opt',TLS='independently owned test P256 CA+leaf through documented TLS import flags; normal API CA/SAN checks, Chromium pinned SPKI for local fixture; separate control CA obtained from authenticated node material flow',not_covered=['full host/VM reboot and hardware','normal external DNS/public reachability/OS TUN/T04','new actual forwarding or backup/restore matrix','TLS renewal/ACME and upgrades']),
 fixture_breakpoint=dict(original='ubuntu-probe1 official Controller install exits1 B17_CONTROLLER_CONFIG_INVALID',cause='own prepare umask left /opt0700; dedicated UID cannot execute valid frozen binary',evidence=load(run/'opt-permission-diagnosis.json'),resolution='only own public /opt to0755; same config/CA/intent/password and exact candidate resumed in ubuntu-probe2; original fail retained'),
 fixed_B16_outer_UI_recheck=rechecked,node_only=dict(reused_evidence=str(ROOT/'scripts/integration/b16service/evidence.json'),sha256=sha(ROOT/'scripts/integration/b16service/evidence.json'),not_repeated=True),
 timing=dict(ubuntu_prefix_seconds=records['ubuntu']['controller_only']['seconds'],alpine_prefix_seconds=records['alpine']['controller_only']['seconds'],ubuntu_both_seconds=records['ubuntu']['both']['seconds'],alpine_both_seconds=records['alpine']['both']['seconds'],failed_fixture_seconds=load(run/'ubuntu-probe1/result.json')['seconds'],boundary='separate automated segment wall times, not continuous human-install SLA; includes native verification/service operations and UI'),
 cleanup=dict(own_processes_absent=True,own_cgroups_removed=True,normal_services_stopped=True,old_B16_source_user_files_unchanged=True,RC4_archive_and_manifest_unchanged=True,executable_copy_reclamation=reclaim,preserved_user_files_hash_checked=len(preserved),private_log_scan=dict(files=len(logs),patterns=len(patterns),findings=findings)),
 private_evidence_root=str(run),private_evidence_sha256={f:sha(run/f)for f in evidence_files})
raw=json.dumps(e,ensure_ascii=False,indent=2)+'\n';assert not any(s in raw.encode()for s in patterns),'secret in public evidence';(source/'evidence.json').write_text(raw)
(ROOT/'.local/b17-service-acceptance.json').write_text(json.dumps(dict(result=e['result'],addon_archive_sha256=h['addon_sha256'],controller_only=['ubuntu','alpine'],both=['ubuntu','alpine'],first_product_breakpoint=None,resources_stopped=True,root_free_after_cleanup=reclaim['free_after'],report=str(source/'FINAL.md'),evidence=str(source/'evidence.json'),reconstruct_binaries_before_reboot_of_test_roots=True,report_sha256=sha(source/'FINAL.md'),evidence_sha256=sha(source/'evidence.json')),ensure_ascii=False,indent=2)+'\n')
print('B17 local platform role evidence published; no product breakpoint; old data and RC4 unchanged, all own resources stopped')
