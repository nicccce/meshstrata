#!/usr/bin/env python3
"""Recovery COPIES of stopped own batch2 state; no installs or old-state writes."""
import hashlib,json,os,shutil,subprocess,sys,tarfile
from pathlib import Path
sys.dont_write_bytecode=True
from environment import ROOT
os.umask(0o077)
run=Path(sys.argv[1]).resolve();assert run.parent==ROOT/'.local/i04release' and not run.exists()
run.mkdir(mode=0o700);(run/'owner.json').write_text(json.dumps(dict(purpose='batch3 independent recovery copies',host_services_allowed=False)))
old=ROOT/'.local/i04installjourney/run1';source=old/'journey1';proof={}
for name in ('ubuntu','alpine'):
 src=old/(name+'-root');dst=run/(name+'-root');assert not any(src.glob('.ij-cgroup')) or not Path((src/'.ij-cgroup').read_text().strip()).exists()
 # cp -a preserves dedicated UID ownership and exact modes; independent inodes.
 dst.mkdir(mode=0o755)
 for p in src.iterdir():
  if p.name in ('dev','proc','sys','run','tmp','offline','secure','trusted','prerequisite') or p.name.startswith(('.ij-','.q1b','.meshstrata-')):continue
  subprocess.run(['cp','-a','--reflink=auto','--',str(p),str(dst/p.name)],check=True)
 for directory in ('proc','sys','dev','run','tmp'):(dst/directory).mkdir(exist_ok=True)
 dst.chmod(0o755);(dst/'tmp').chmod(0o1777);(dst/'.meshstrata-release').write_text(name+'\n')
 files=['etc/meshstrata-node/agent.json','var/lib/meshstrata-node/setup/material.json','var/lib/meshstrata-node/identity/management-identity.json','opt/meshstrata-node/meshstrata-agent','opt/meshstrata-node/mihomo']
 proof[name]={}
 for f in files:
  if not(src/f).exists():continue
  a,b=src/f,dst/f;assert a.stat().st_ino!=b.stat().st_ino and a.read_bytes()==b.read_bytes()
  proof[name][f]=hashlib.sha256(a.read_bytes()).hexdigest()
state=run/'state';state.mkdir(mode=0o700)
for name in ('controller','controller-keys','browser-tls','tls-fixture'):shutil.copytree(source/name,state/name,symlinks=True)
for name in ('controller.json','browser-input.json'):
 text=(source/name).read_text().replace(str(source),str(state));(state/name).write_text(text)
(run/'recovery-copy.json').write_text(json.dumps(dict(source=str(old),independent_inodes=True,product_files=proof),indent=2))
pkg=ROOT/'.local/i04-batch2-release/linux-amd64'
assert hashlib.sha256((pkg.parent/'meshstrata-node-linux-amd64.tar.gz').read_bytes()).hexdigest()=='5596cf243091f3529772020775c9ab07f4eff099243276a6451fd86ef9ce51f8'
assert hashlib.sha256((pkg/'review-key.pub').read_bytes()).hexdigest()=='19b1d268fa2017621979f476748e920e37b4ef140fdddfa5d0a13bf612a77189'
p=subprocess.run(['openssl','pkeyutl','-verify','-pubin','-inkey',str(pkg/'review-key.pub'),'-rawin','-in',str(pkg/'SHA256SUMS'),'-sigfile',str(pkg/'SHA256SUMS.sig')],capture_output=True);assert p.returncode==0
for line in (pkg/'SHA256SUMS').read_text().splitlines():
 digest,file=line.split();assert '/' not in file and hashlib.sha256((pkg/file).read_bytes()).hexdigest()==digest
frozen=run/'frozen-source';frozen.mkdir();hashes=json.loads((pkg/'source-files.json').read_text())
with tarfile.open(pkg/'source.tar.gz') as archive:
 members=archive.getmembers();assert all(m.isfile() and m.name in hashes for m in members)
 assert set(m.name for m in members)==set(hashes)
 for m in members:assert hashlib.sha256(archive.extractfile(m).read()).hexdigest()==hashes[m.name]
 archive.extractall(frozen,filter='data')
(run/'package-proof.json').write_text(json.dumps(dict(signature_verified=True,all_signed_payloads_verified=True,frozen_source_members=len(hashes),source_digest=hashlib.sha256((pkg/'source-files.json').read_bytes()).hexdigest()),indent=2))
print('own independent recovery copies and signed frozen source prepared')
