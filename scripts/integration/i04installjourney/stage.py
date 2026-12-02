#!/usr/bin/env python3
"""Stage reviewed public offline files and genuine sudo only in own roots."""
import hashlib,json,shutil,subprocess,sys
from pathlib import Path
sys.dont_write_bytecode=True
from environment import ROOT,owned,command
run=owned(Path(sys.argv[1]));package=ROOT/'.local/i04-batch2-release/linux-amd64'
pins={'install.sh':'9837e9f8b9ff772f808c8a00a3fd51f296ae58d8282c17957b3bb3bbb9514bb7','meshstrata-installer':'303ebb4fe1fb38d236d0540c9f9da8bf2bf0a9515cbb6cc7e109beb741be3a3d','review-key.pub':'19b1d268fa2017621979f476748e920e37b4ef140fdddfa5d0a13bf612a77189'}
for name,digest in pins.items():assert hashlib.sha256((package/name).read_bytes()).hexdigest()==digest
assert hashlib.sha256((package.parent/'meshstrata-node-linux-amd64.tar.gz').read_bytes()).hexdigest()=='5596cf243091f3529772020775c9ab07f4eff099243276a6451fd86ef9ce51f8'
for name in ('ubuntu','alpine'):
 root=run/(name+'-root');dest=root/'offline'
 if not dest.exists():shutil.copytree(package,dest)
 else:
  for p in package.iterdir():
   if p.is_file():assert hashlib.sha256((dest/p.name).read_bytes()).digest()==hashlib.sha256(p.read_bytes()).digest()
 for folder in ('trusted','secure'):(root/folder).mkdir(mode=0o700,exist_ok=True)
 pub=root/'trusted/release.pub'
 if pub.exists():assert hashlib.sha256(pub.read_bytes()).hexdigest()==pins['review-key.pub']
 else:shutil.copyfile(package/'review-key.pub',pub);pub.chmod(0o600)
 if name=='alpine':assert subprocess.run(command(run,name,'/bin/sh','-c','command -v openssl'),capture_output=True).returncode!=0
root=run/'ubuntu-root';(root/'prerequisite').mkdir(mode=0o700,exist_ok=True)
review=json.loads((run/'prerequisite/result.json').read_text());deb=run/'prerequisite/sudo.deb'
assert hashlib.sha256(deb.read_bytes()).hexdigest()==review['sha256']
shutil.copyfile(deb,root/'prerequisite/sudo.deb')
with open(run/'sudo-install.log','ab') as log:
 subprocess.run(command(run,'ubuntu','dpkg','-i','/prerequisite/sudo.deb'),stdout=log,stderr=log,check=True)
print('reviewed public package staged; real sudo installed only inside own Ubuntu; Alpine OpenSSL absent')
