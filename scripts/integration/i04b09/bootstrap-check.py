#!/usr/bin/env python3
"""Exercise copied UI argv against the unchanged frozen bootstrap without OpenSSL.
Uses a fresh, minimal Alpine BusyBox/musl chroot and verify-only. Never installs
services, edits the frozen package, or changes the existing Alpine root.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
ROOT=Path(__file__).resolve().parents[3]
p=argparse.ArgumentParser();p.add_argument('--command',type=Path,required=True);p.add_argument('--approved-trust',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
os.umask(0o077);a.output.mkdir(parents=True,mode=0o700,exist_ok=False);out=a.output.resolve();ch=out/'root';ch.mkdir()
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
package=ROOT/'.local/i04-batch2-release/linux-amd64';approved=json.loads(a.approved_trust.read_text());before={p.name:sha(p) for p in package.iterdir() if p.is_file()}
assert before['install.sh']==approved['bootstrap_sha256']
assert before['meshstrata-installer']==approved['installer_sha256']
assert before['review-key.pub']==approved['signer_key_sha256']
args=shlex.split(a.command.read_text())
assert args[:2]==['sh','./install.sh'],'use the actual Alpine/root clipboard command'
assert args[-2]=='<' and args[-1].startswith('/')
args=args[2:-2]
get=lambda flag:args[args.index(flag)+1]
assert get('--installer-sha256')==approved['installer_sha256'];assert get('--trust-key-sha256')==approved['signer_key_sha256']
# Only test setup paths change. Product argv is preserved, including three distinct
# trust values and every protection flag. Verify-only prevents input/service work.
for folder in ('bin','usr/bin','usr/sbin','sbin','lib','etc','tmp','package'):(ch/folder).mkdir(parents=True,exist_ok=True)
base=ROOT/'.local/i04q1b/alpine-root'
shutil.copyfile(base/'bin/busybox',ch/'bin/busybox');(ch/'bin/busybox').chmod(0o755)
shutil.copyfile(base/'lib/ld-musl-x86_64.so.1',ch/'lib/ld-musl-x86_64.so.1');(ch/'lib/ld-musl-x86_64.so.1').chmod(0o755)
for applet in ('sh','dirname','sha256sum','wc','tr','awk','mktemp','rm','cp','chmod'):(ch/'bin'/applet).symlink_to('busybox')
shutil.copyfile(base/'etc/alpine-release',ch/'etc/alpine-release')
for source in package.iterdir():
 if source.is_file():shutil.copy2(source,ch/'package'/source.name)
key=get('--trust-key');assert key.startswith('/') and '..' not in Path(key).parts
key_destination=ch/key.lstrip('/');key_destination.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(package/'review-key.pub',key_destination)
assert subprocess.run(['chroot',str(ch),'/bin/sh','-c','command -v openssl'],capture_output=True).returncode!=0
checks=[]
def trial(name,flags,accepted):
 command=['chroot',str(ch),'/bin/sh','-c','cd /package && exec sh ./install.sh "$@"','--',*flags,'--verify-only']
 result=subprocess.run(command,input=b'INPUT_MUST_NOT_BE_CONSUMED',capture_output=True,timeout=45)
 assert (result.returncode==0)==accepted,name
 if accepted:
  value=json.loads(result.stdout);assert value['package_verified'] is True and value['installed'] is False and value['service_running'] is False and value['setup_reported'] is False
 else:assert b'INSTALL_PACKAGE_UNTRUSTED' in result.stderr,name
 checks.append({'name':name,'accepted':accepted,'exit_code':result.returncode})
def change(flag,value=None):
 result=list(args);i=result.index(flag)
 if value is None:del result[i:i+2]
 else:result[i+1]=value
 return result
trial('old_page_command_without_independent_installer_hash_refused',change('--installer-sha256'),False)
trial('wrong_independent_installer_hash_refused',change('--installer-sha256','0'*64),False)
trial('malformed_independent_installer_hash_refused',change('--installer-sha256','G'*64),False)
trial('signer_hash_remains_independent_and_wrong_signer_refused',change('--trust-key-sha256','0'*64),False)
trial('actual_page_copied_command_with_correct_independent_hash_accepted_no_openssl',args,True)
after={p.name:sha(p) for p in package.iterdir() if p.is_file()};assert before==after
result={'passed':True,'environment':{'alpine_release':(ch/'etc/alpine-release').read_text().strip(),'openssl_present':False,'busybox_sha256':sha(ch/'bin/busybox'),'musl_sha256':sha(ch/'lib/ld-musl-x86_64.so.1')},'frozen_bootstrap_sha256':before['install.sh'],'frozen_installer_sha256':before['meshstrata-installer'],'clipboard_command_sha256':sha(a.command),'checks':checks,'frozen_package_unchanged':True,'scope':'Actual frozen bootstrap and Go verifier; fresh minimal Alpine userspace, verify-only, no service installation or platform lifecycle acceptance'}
(out/'result.json').write_text(json.dumps(result,indent=2)+'\n');print('B09 copied-command/frozen-bootstrap differential passed: no OpenSSL, missing/wrong/malformed installer hash refused, correct hash accepted; package unchanged.')
