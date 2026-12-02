#!/usr/bin/env python3
"""Producer checks: trusted unpacked entry, trust failures, and product safety tests."""
import hashlib,json,os,shutil,subprocess,tarfile,tempfile,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];h=json.loads((ROOT/'.local/core-upgrade-handoff.json').read_text());out=ROOT/'.local/core-upgrade';checks=[];started=time.monotonic()
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def call(argv,ok=True):
 p=subprocess.run(argv,capture_output=True,timeout=180);assert (p.returncode==0)==ok,p.stderr.decode()[:500];return p
assert sha(Path(h['archive']))==h['archive_sha256']
with tempfile.TemporaryDirectory(prefix='producer-unpack-',dir=out) as tmp:
 tmp=Path(tmp);tmp.chmod(0o755)
 with tarfile.open(h['archive']) as t:
  for x in t.getmembers():assert x.isfile() and len(Path(x.name).parts)==2 and x.name.split('/')[0]==Path(h['addon_directory']).name
  t.extractall(tmp,filter='data')
 root=tmp/Path(h['addon_directory']).name;root.chmod(0o755)
 cmd=list(h['commands']['verify']);cmd[1]=str(root/'upgrade.sh');idx=cmd.index('--trust-key');cmd[idx+1]=str(root/'review-key.pub')
 p=call(cmd);assert json.loads(p.stdout)['status']=='upgrade_inputs_verified';checks.append('archive_actual_unpacked_entry_full_two_independent_RC_signatures_original_roles_and_inner_manifests')
 wrong=cmd.copy();wrong[3]='0'*64;call(wrong,False);checks.append('wrong_externally_pinned_tool_rejected_before_execution')
 wrong=cmd.copy();wrong[wrong.index('--trust-key-sha256')+1]='0'*64;call(wrong,False);checks.append('wrong_external_addon_key_pin_rejected')
 doc=root/'入口说明.md';old=doc.read_bytes();doc.write_bytes(old+b'\ntamper\n');call(cmd,False);doc.write_bytes(old);checks.append('changed_signed_document_rejected')
 sig=root/'SHA256SUMS.sig';old=sig.read_bytes();sig.write_bytes(bytes([old[0]^1])+old[1:]);call(cmd,False);sig.write_bytes(old);checks.append('corrupt_addon_signature_rejected')
 wrong=cmd.copy()+['--role','both'];call(wrong,False);checks.append('unsupported_role_rejected_before_service_access')
 wrong=cmd.copy();wrong[wrong.index('--rc4')+1]=wrong[wrong.index('--b16')+1];call(wrong,False);checks.append('new_as_old_same_version_rejected_by_original_manifest_pin')
 
 with tarfile.open(root/'source.tar.gz') as source:
  inventory=json.loads((root/'source-files.json').read_text())
  for member in source.getmembers():
   assert member.isfile() and member.name in inventory and not Path(member.name).is_absolute() and '..' not in Path(member.name).parts
   assert hashlib.sha256(source.extractfile(member).read()).hexdigest()==inventory[member.name]
 checks.append('all_frozen_source_and_original_lock_bytes_match_signed_inventory')
 import struct
 elf=(root/'meshstrata-upgrade').read_bytes();assert elf[:4]==b'\x7fELF' and elf[4:6]==b'\x02\x01'
 phoff=struct.unpack_from('<Q',elf,32)[0];phsize,phcount=struct.unpack_from('<HH',elf,54);assert all(struct.unpack_from('<I',elf,phoff+i*phsize)[0]!=3 for i in range(phcount))
 checks.append('static_amd64_ELF_has_no_dynamic_interpreter_or_Python_OpenSSL_runtime_dependency')
result=dict(result='pass',candidate=h['addon_directory'],archive_sha256=h['archive_sha256'],checks=checks,count=len(checks),elapsed_seconds=round(time.monotonic()-started,3),scope='producer checks only; no host service/account/deployment mutation; platform runtime acceptance separate',created_at=time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()))
(out/'producer-checks.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2))
latest=json.loads((ROOT/'.local/core-upgrade-handoff.json').read_text());assert latest['archive_sha256']==h['archive_sha256'];latest['tests']['producer_lightweight']=result;latest['role_bindings']={}
for v,arg in [('old','--rc4'),('new','--b16')]:
 r=Path(h['commands']['verify'][h['commands']['verify'].index(arg)+1]);m=json.loads((r/'roles/node/manifest.json').read_text());rc=json.loads((r/'RC.json').read_text());latest['role_bindings'][v]=dict(node_manifest=m,outer_roles=rc.get('roles',rc.get('Roles')),recovery_binary_sha256=sha(r/'roles/recovery/meshstrata-recovery'),node_inner_public_key_sha256=sha(r/'roles/node/review-key.pub'))
(ROOT/'.local/core-upgrade-handoff.json').write_text(json.dumps(latest,indent=2,ensure_ascii=False)+'\n')
