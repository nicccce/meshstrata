#!/usr/bin/env python3
"""Offline authenticity, exact paths/platforms, source correspondence and rebuild."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile
ROOT=Path(__file__).resolve().parents[3]
def sha(data):return hashlib.sha256(data).hexdigest()
def main():
 p=argparse.ArgumentParser();p.add_argument('--package',type=Path,required=True);p.add_argument('--signing-key',type=Path);p.add_argument('--output',type=Path,required=True);args=p.parse_args()
 package=args.package.resolve();key=package/'review-key.pub';fingerprint=sha(key.read_bytes());checks=[]
 def verify(path,ok):
  for entry in (['sh',str(path/'install.sh')],[str(path/'meshstrata-installer'),'--bundle',str(path)]):
   proc=subprocess.run([*entry,'--trust-key',str(key),'--trust-key-sha256',fingerprint,'--installer-sha256',sha((package/'meshstrata-installer').read_bytes()),'--verify-only'],capture_output=True,timeout=30)
   assert (proc.returncode==0)==ok,'package verification mismatch '+str(path)+' '+proc.stderr.decode()[:200]
   if ok:assert json.loads(proc.stdout)['package_verified']
 verify(package,True);checks.append('trusted_bootstrap_and_go_verifier_accept_complete_signed_package')
 with tempfile.TemporaryDirectory(prefix='q1b-verify-',dir=ROOT/'.local/i04q1b') as temp:
  temp=Path(temp)
  def trial(name,mutate):
   copy=temp/name;shutil.copytree(package,copy,copy_function=os.link);mutate(copy);verify(copy,False);checks.append(name)
  def write(path,data):path.unlink();path.write_bytes(data)
  def resign(copy):
   files=(copy/'SHA256SUMS').read_text().splitlines();sums=''.join(sha((copy/line.split('  ')[1]).read_bytes())+'  '+line.split('  ')[1]+'\n' for line in files);write(copy/'SHA256SUMS',sums.encode());(copy/'SHA256SUMS.sig').unlink()
   subprocess.run(['openssl','pkeyutl','-sign','-rawin','-inkey',str(args.signing_key.resolve()),'-in',str(copy/'SHA256SUMS'),'-out',str(copy/'SHA256SUMS.sig')],check=True,capture_output=True)
  trial('bad_signature_refused',lambda c:write(c/'SHA256SUMS.sig',bytes(64)))
  trial('payload_hash_refused',lambda c:write(c/'meshstrata-agent',b'tamper'))
  trial('bootstrap_hash_refused',lambda c:write(c/'install.sh',(c/'install.sh').read_bytes()+b'\n#tamper\n'))
  def symlink(c):
   path=c/'mihomo';path.unlink();path.symlink_to(package/'mihomo')
  trial('payload_symlink_refused',symlink)
  def path_escape(c):
   write(c/'SHA256SUMS',(c/'SHA256SUMS').read_bytes().replace(b'  mihomo\n',b'  ../mihomo\n'));(c/'SHA256SUMS.sig').unlink();subprocess.run(['openssl','pkeyutl','-sign','-rawin','-inkey',str(args.signing_key.resolve()),'-in',str(c/'SHA256SUMS'),'-out',str(c/'SHA256SUMS.sig')],check=True,capture_output=True)
  if args.signing_key:
   trial('signed_path_escape_refused',path_escape)
   # Bootstrap authenticates bytes but Go must refuse semantically unsupported
   # signed metadata before it reads any node input or touches the filesystem.
   for field,value in [('os','freebsd'),('architecture','arm64'),('build_commit','5017722'),('dirty',False),('mihomo_version','latest')]:
    copy=temp/('metadata-'+field);shutil.copytree(package,copy,copy_function=os.link);manifest=json.loads((copy/'manifest.json').read_bytes());manifest[field]=value;write(copy/'manifest.json',(json.dumps(manifest)+'\n').encode());resign(copy)
    proc=subprocess.run([str(copy/'meshstrata-installer'),'--bundle',str(copy),'--trust-key',str(key),'--trust-key-sha256',fingerprint,'--installer-sha256',sha((package/'meshstrata-installer').read_bytes()),'--verify-only'],capture_output=True,timeout=30)
    assert proc.returncode!=0 and b'INSTALL_PACKAGE_UNTRUSTED' in proc.stderr;checks.append('signed_wrong_'+field+'_refused')
  wrong=subprocess.run(['sh',str(package/'install.sh'),'--trust-key',str(key),'--trust-key-sha256',fingerprint,'--installer-sha256','0'*64,'--verify-only'],capture_output=True,timeout=30);assert wrong.returncode!=0;checks.append('independent_wrong_installer_pin_refused')
  bad=subprocess.run(['sh',str(package/'install.sh'),'--trust-key',str(key),'--trust-key-sha256','0'*64,'--verify-only'],capture_output=True,timeout=30);assert bad.returncode!=0;checks.append('independent_wrong_trust_pin_refused')
  # Rebuild from the exact inventoried snapshot; no git HEAD or concurrent
  # working-tree content enters the rebuild. trimpath removes temporary paths.
  source=temp/'rebuild';source.mkdir()
  inventory=json.loads((package/'source-files.json').read_bytes());manifest=json.loads((package/'manifest.json').read_bytes())
  with tarfile.open(package/'source.tar.gz') as archive:
   members=archive.getmembers();assert {m.name for m in members}==set(inventory)
   for m in members:
    assert m.isfile() and not Path(m.name).is_absolute() and '..' not in Path(m.name).parts
    data=archive.extractfile(m).read();assert sha(data)==inventory[m.name]
    dest=source/m.name;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(data)
  checks.append('every_archived_source_and_embedded_ui_byte_matches_signed_inventory')
  env=os.environ.copy();env.update(CGO_ENABLED='0',GOMAXPROCS='2',GOCACHE=str(ROOT/'.local/cache/go'),GOTMPDIR=str(ROOT/'.local/cache/go-tmp'),GOTOOLCHAIN='local',GOPROXY='off',GOSUMDB='off',GOOS='linux',GOARCH='amd64')
  flags=' '.join('-X github.com/nicccce/meshstrata/internal/buildinfo.'+k+'='+v for k,v in [('Version',manifest['version']),('Commit',manifest['build_commit']),('BuildTime',manifest['build_time'])])
  for component in ('installer','agent','controller'):
   binary=temp/('rebuilt-'+component)
   subprocess.run(['go','build','-mod=readonly','-p','2','-trimpath','-buildvcs=false','-ldflags',flags,'-o',str(binary),'./'+component+'/cmd'],cwd=source,env=env,check=True)
   assert sha(binary.read_bytes())==sha((package/('meshstrata-'+component)).read_bytes());checks.append(component+'_rebuild_byte_identical_from_inventoried_source')
   elf=subprocess.run(['readelf','-l',str(binary)],capture_output=True,check=True);assert b'INTERP' not in elf.stdout
  checks.append('three_static_linux_amd64_elf_binaries')
 args.output.parent.mkdir(parents=True,exist_ok=True);args.output.write_text(json.dumps(dict(result='pass',checks=checks,package_sha256=sha((package/'SHA256SUMS').read_bytes()),manifest=manifest,key_file_sha256=fingerprint,signing_fault_injection=bool(args.signing_key)),indent=2)+'\n')
 print(json.dumps(dict(result='pass',checks=len(checks),evidence=str(args.output))))
if __name__=='__main__':main()
