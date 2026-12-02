#!/usr/bin/env python3
"""Non-service checks of the ordinary offline entry; all faults use OWN copies."""
import hashlib,json,os,shutil,struct,subprocess,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];BASE=ROOT/'.local/localrc';RC=BASE/'unpacked/meshstrata-local-rc4';P=json.loads((BASE/'build-result-rc4.json').read_text());sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
def command(root=RC,key=None,pin=None,verifier=None):return ['sh',str(root/'rc.sh'),'--trust-key',str(key or RC/'review-key.pub'),'--trust-key-sha256',pin or P['rc_public_key_file_sha256'],'--verifier-sha256',verifier or P['verifier_sha256']]
def main():
 checks=[]
 def run(label,args,ok=False):
  p=subprocess.run(args,capture_output=True,timeout=120);assert (p.returncode==0)==ok,label;checks.append(label)
 run('approved_unpacked_full_signature_and_role_preflight',command()+['verify'],True)
 run('wrong_independent_verifier_hash_refused_before_execution',command(verifier='0'*64)+['verify'])
 run('wrong_independent_public_key_hash_refused',command(pin='0'*64)+['verify'])
 run('installer_role_override_flags_refused',command()+['installer','--bundle=/tmp/other','--verify-only'])
 run('recovery_role_override_flags_refused',command()+['recovery','restore','--controller-sha256='+'0'*64])
 with tempfile.TemporaryDirectory(prefix='own-preflight-',dir=BASE) as tmp:
  temp=Path(tmp);variant=temp/'variant';shutil.copytree(RC,variant,copy_function=os.link)
  path=variant/'roles/controller/meshstrata-controller';path.unlink();shutil.copyfile(variant/'roles/node/meshstrata-controller',path)
  run('controller_payload_swap_refused_before_trusting_metadata',command(variant)+['verify'])
  # A newly authenticated but incorrectly assigned role must also fail. Only
  # replace hardlinks before writing, preserving every byte of the real RC.
  key=temp/'test-signing.pem';pub=temp/'test-signing.pub'
  subprocess.run(['openssl','genpkey','-algorithm','ED25519','-out',str(key)],check=True,capture_output=True);key.chmod(0o600)
  subprocess.run(['openssl','pkey','-in',str(key),'-pubout','-out',str(pub)],check=True,capture_output=True)
  idx=json.loads((variant/'RC.json').read_text());idx['files']['roles/controller/meshstrata-controller']=sha(path);idx['pins']['controller_sha256']=sha(path)
  data=(json.dumps(idx,ensure_ascii=False,sort_keys=True,indent=2)+'\n').encode();(variant/'RC.json').unlink();(variant/'RC.json').write_bytes(data)
  sums=''.join(sha(variant/line.split('  ')[1])+'  '+line.split('  ')[1]+'\n' for line in (variant/'SHA256SUMS').read_text().splitlines());(variant/'SHA256SUMS').unlink();(variant/'SHA256SUMS').write_text(sums);(variant/'SHA256SUMS.sig').unlink()
  subprocess.run(['openssl','pkeyutl','-sign','-rawin','-inkey',str(key),'-in',str(variant/'SHA256SUMS'),'-out',str(variant/'SHA256SUMS.sig')],check=True,capture_output=True)
  run('wrong_controller_role_refused_even_with_valid_test_outer_signature',command(variant,pub,sha(pub))+['verify'])
 assert sha(BASE/'rebuilt-rc4')==P['verifier_sha256'];checks.append('standard_library_verifier_frozen_source_byte_identical_rebuild_with_fixed_buildid')
 result=dict(result='pass',checks=checks,rc_index_sha256=sha(RC/'RC.json'),verifier_sha256=P['verifier_sha256'],rebuilt_verifier_sha256=sha(BASE/'rebuilt-rc4'));(BASE/'preflight-result.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(dict(result='pass',checks=len(checks))))
if __name__=='__main__':main()
