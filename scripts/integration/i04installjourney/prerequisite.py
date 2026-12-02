#!/usr/bin/env python3
"""Fetch only Ubuntu sudo, pinned by the reviewed root's signed APT metadata."""
import hashlib,json,subprocess,sys,urllib.request
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
out=Path(sys.argv[1]).resolve()/'prerequisite';out.mkdir(mode=0o700,exist_ok=True)
reviewed=ROOT/'.local/i04q1b/ubuntu-root'
lists=reviewed/'var/lib/apt/lists'
release=lists/'archive.ubuntu.com_ubuntu_dists_noble-updates_InRelease'
packages=lists/'archive.ubuntu.com_ubuntu_dists_noble-updates_main_binary-amd64_Packages'
with open(out/'gpgv.log','wb') as log:
 p=subprocess.run(['gpgv','--keyring',str(reviewed/'usr/share/keyrings/ubuntu-archive-keyring.gpg'),'--output','-',str(release)],stdout=subprocess.PIPE,stderr=log)
assert p.returncode==0,'APT metadata signature verification failed'
(out/'Release').write_bytes(p.stdout)
payload=(out/'Release').read_text();sha_section=payload.split('SHA256:\n',1)[1].split('\nSHA512:',1)[0]
expected=next(line.split()[0] for line in sha_section.splitlines() if line.split()[-1:] == ['main/binary-amd64/Packages'])
assert hashlib.sha256(packages.read_bytes()).hexdigest()==expected
stanza=next(s for s in packages.read_text().split('\n\n') if s.startswith('Package: sudo\n'))
fields=dict(line.split(': ',1) for line in stanza.splitlines() if ': ' in line and not line.startswith(' '))
url='https://archive.ubuntu.com/ubuntu/'+fields['Filename']
data=urllib.request.urlopen(url,timeout=40).read()
assert hashlib.sha256(data).hexdigest()==fields['SHA256']
dest=out/'sudo.deb';dest.write_bytes(data)
(out/'result.json').write_text(json.dumps(dict(source=url,version=fields['Version'],sha256=fields['SHA256'],bytes=len(data),metadata_signature_verified=True,packages_sha256_verified=True,scope='genuine Ubuntu24.04 sudo prerequisite; no host package installation'),indent=2)+'\n')
print('signed-metadata-pinned Ubuntu sudo downloaded; host unchanged')
