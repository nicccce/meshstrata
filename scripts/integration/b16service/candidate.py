#!/usr/bin/env python3
"""Consume independent handoff pins; native verifier checks outer/inner signatures."""
import hashlib,json,os,subprocess,sys
from pathlib import Path
sys.dont_write_bytecode=True
from environment import ROOT,owned
sha=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest()
def check(run):
 h=json.loads((ROOT/'.local/b16-rc-handoff.json').read_text());rc=Path(h['directory']);assert h['status']in ('candidate_ready_for_independent_acceptance','assembly_verified_local_candidate_platform_acceptance_separate')
 for p,key in [(Path(h['archive']),'archive_sha256'),(rc/'rc.sh','bootstrap_sha256'),(Path(h['public_key']),'public_key_sha256'),(rc/'meshstrata-rc','verifier_sha256'),(rc/'RC.json','manifest_sha256'),(rc/'SHA256SUMS','sha256sums_sha256')]:assert sha(p)==h[key]
 p=subprocess.run(h['commands']['verify'],capture_output=True,timeout=90,env=dict(os.environ,GOMAXPROCS='2'));assert p.returncode==0,'approved RC verifier refused candidate';receipt=json.loads(p.stdout);assert receipt['status']=='local_rc_verified'
 idx=json.loads((rc/'RC.json').read_text())
 for name,role in h['roles'].items():assert sha(role['path'])==role['sha256']and Path(role['path'])==rc/idx['roles'][name]
 package=Path(h['roles']['agent']['path']).parent
 for name,digest in h['templates'].items():assert sha(package/name)==digest
 assert sha(package/'SHA256SUMS')==h['node_package_sha256sums_sha256']
 h['verified_receipt']=receipt;h['node_package']=str(package);(run/'candidate.json').write_text(json.dumps(h,indent=2)+'\n');print('candidate outer/inner signatures, independent pins, all role/template hashes verified',flush=True);return h
if __name__=='__main__':check(owned(Path(sys.argv[1])))
