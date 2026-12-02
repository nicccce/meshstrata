"""Pinned independent signature review and ORIGINAL in-platform verify probe."""
import json,os,re,shutil,subprocess
from pathlib import Path
from environment import ROOT,owned,target,command
from checks import sha,critical_files,role_processes
PIN=dict(archive_sha256='a862425ef8c3ca04c2f867145e61632fb34919728be93426d39b19b654707abb',manifest_sha256='66aabc8b451427ae27780b94ccb6ddd2016a88bdce89c9f811cfbc12f15e73a5',signed_sums_sha256='6e1ebad89216286618ab7830da46b6696812d946f5d1b7b21752a2b3dfa77905',public_key_sha256='f04ebb5b4490c92d3710ce3664c25911cfdb26dfd63593fd74298f6522d3d713',tool_sha256='03ca62a77c37a2cb07e79dff9e23d2acce2f919241e9ff8b784f926ef502efb9',entry_sha256='cc7c6ecffc78025f0ee88b9cee6f449f80ec36e3e421f27396d66b8abaab6359')
def review(run):
 run,_=owned(run);hpath=ROOT/'.local/core-upgrade-handoff.json';h=json.loads(hpath.read_text());assert h['status']=='executable_candidate_ready_independent_runtime_acceptance_pending';assert all(h[k]==v for k,v in PIN.items()),'candidate changed: explicit new review required'
 d=Path(h['addon_directory']);assert d==ROOT/'.local/core-upgrade-release/node-rc4-b16-v2'
 for field,path in [('archive_sha256',Path(h['archive'])),('manifest_sha256',d/'manifest.json'),('signed_sums_sha256',d/'SHA256SUMS'),('public_key_sha256',d/'review-key.pub'),('tool_sha256',d/'core-upgrade.py'),('entry_sha256',d/'upgrade.sh')]:assert sha(path)==PIN[field],field+' mismatch'
 p=subprocess.run(['openssl','pkeyutl','-verify','-pubin','-inkey',str(d/'review-key.pub'),'-rawin','-in',str(d/'SHA256SUMS'),'-sigfile',str(d/'SHA256SUMS.sig')],capture_output=True,timeout=10);assert p.returncode==0,'addon independent Ed25519 signature rejected'
 names=[]
 for line in(d/'SHA256SUMS').read_text().splitlines():
  digest,name=line.split('  ');assert Path(name).name==name and name not in names and sha(d/name)==digest;names.append(name)
 saved=run/'reviewed-handoff.json'
 if not saved.exists():saved.write_bytes(hpath.read_bytes());saved.chmod(0o600)
 else:
  previous=json.loads(saved.read_text())
  for k in (*PIN.keys(),'addon_directory','archive','commands','action_parameters','runtime_dependencies','profiles'):
   assert previous[k]==h[k],'reviewed candidate contract/bytes changed: '+k
  if saved.read_bytes()!=hpath.read_bytes():
   snapshot=run/('handoff-observation-'+sha(hpath)+'.json')
   if not snapshot.exists():snapshot.write_bytes(hpath.read_bytes());snapshot.chmod(0o600)
 return h,dict(result='pass',trust_source='explicit producer handoff independently pinned by acceptance; previous original RC4/B16 review pins retained',pins=PIN,signed_files=names,runtime_dependencies=h['runtime_dependencies'])
def probe(run,name,out):
 h,proof=review(run);_,root,_=target(run,name);dest=root/'upgrade/candidate'
 if not dest.exists():shutil.copytree(h['addon_directory'],dest);dest.chmod(0o755)
 else:
  original=Path(h['addon_directory'])
  assert {p.name for p in dest.iterdir()}=={p.name for p in original.iterdir()}
  for p in original.iterdir():assert sha(dest/p.name)==sha(p),'existing own staged candidate differs'
 for f in dest.iterdir():assert not f.is_symlink()and f.is_file();f.chmod(0o755 if f.name=='upgrade.sh'else 0o644)
 deps=subprocess.run(command(run,name,'/bin/sh','-c','for dependency in python3 openssl systemctl rc-service; do if command -v "$dependency" >/dev/null 2>&1; then printf "%s=present\\n" "$dependency"; else printf "%s=absent\\n" "$dependency"; fi; done'),capture_output=True,timeout=10)
 before=critical_files(run,name);processes=role_processes(run,name,'node');argv=h['commands']['verify'];mapping={str(Path(h['addon_directory'])/'upgrade.sh'):'/upgrade/candidate/upgrade.sh',h['public_key']:'/upgrade/candidate/review-key.pub',str(ROOT/'.local/localrc-delivery/meshstrata-local-rc4'):'/packages/rc4',str(ROOT/'.local/b16rc-delivery/meshstrata-b16-local-rc1'):'/packages/b16'};argv=[mapping.get(s,s)for s in argv]
 p=subprocess.run(command(run,name,*argv),capture_output=True,timeout=180)
 (out/'candidate-verify.stdout').write_bytes(p.stdout);(out/'candidate-verify.stderr').write_bytes(p.stderr)
 after=critical_files(run,name);assert before==after,'verify changed managed input/identity';assert processes==role_processes(run,name,'node'),'verify changed live service process';assert not(root/'etc/meshstrata-node/.core-upgrade').exists()
 # Shell missing-runtime error contains only static file path/line and command.
 error='python3_missing'if b'python3: not found'in p.stderr or b'python3: command not found'in p.stderr else ('none'if p.returncode==0 else'other_private_error')
 result=dict(result='pass'if p.returncode==0 else'blocked_runtime_prerequisite',signature=proof,command=argv,exit_status=p.returncode,error_type=error,dependency_presence=deps.stdout.decode().splitlines(),managed_files_and_identity_unchanged=True,live_node_process_unchanged=True,upgrade_journal_absent=True,upgrade_not_started=True,private_raw_evidence=str(out),boundary='exact original entry inside actual distro namespace; no dependency installation or substitution; host OpenSSL used only independent signature review')
 (out/'candidate-probe.json').write_text(json.dumps(result,indent=2));return result

if __name__=='__main__':
 import argparse,sys
 p=argparse.ArgumentParser();p.add_argument('run',type=Path);p.add_argument('case');p.add_argument('--output',required=True,type=Path);a=p.parse_args()
 run,_=owned(a.run);out=a.output.resolve();assert out.parent==run and not out.exists();os.umask(0o077);out.mkdir(mode=0o700)
 r=probe(run,a.case,out);print(json.dumps({k:r[k]for k in ('result','exit_status','error_type','dependency_presence')}));sys.exit(0 if r['result']=='pass'else 2)
