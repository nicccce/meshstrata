#!/usr/bin/env python3
"""Review a different signed ready candidate without starting any platform."""
import argparse,hashlib,json,os,re,subprocess,sys,tarfile
from pathlib import Path
sys.dont_write_bytecode=True
from environment import ROOT,owned,resources
from checks import sha
OLD='eda5c588e7b8871aae519c83e99818621e31e6248ba3973d081463fa650f577f'
KEY='f04ebb5b4490c92d3710ce3664c25911cfdb26dfd63593fd74298f6522d3d713'
FIELDS=('archive_sha256','manifest_sha256','signed_sums_sha256','public_key_sha256','tool_sha256','entry_sha256')
def select(run):
 run,ram=owned(run);hpath=ROOT/'.local/core-upgrade-handoff.json';h=json.loads(hpath.read_text())
 if h.get('archive_sha256')==OLD:return dict(status='waiting_for_different_signed_candidate',services_started=False)
 assert 'ready'in h['status']and h['public_key_sha256']==KEY,'ready state and existing independently approved key required'
 d=Path(h['addon_directory']);archive=Path(h['archive']);assert d.parent==ROOT/'.local/core-upgrade-release'and archive.parent==d.parent and d.name.startswith('node-rc4-b16-');assert archive.stat().st_size<32<<20
 for field,path in(('archive_sha256',archive),('manifest_sha256',d/'manifest.json'),('signed_sums_sha256',d/'SHA256SUMS'),('public_key_sha256',d/'review-key.pub'),('tool_sha256',d/'meshstrata-upgrade'),('entry_sha256',d/'upgrade.sh')):assert sha(path)==h[field],field
 assert subprocess.run(['openssl','pkeyutl','-verify','-pubin','-inkey',str(d/'review-key.pub'),'-rawin','-in',str(d/'SHA256SUMS'),'-sigfile',str(d/'SHA256SUMS.sig')],capture_output=True,timeout=10).returncode==0,'signature refused'
 signed=[]
 for line in(d/'SHA256SUMS').read_text().splitlines():
  digest,name=line.split('  ');assert Path(name).name==name and name not in signed and sha(d/name)==digest;signed.append(name)
 text=(json.dumps(h,ensure_ascii=False)+(d/'manifest.json').read_text()+(d/'入口说明.md').read_text()).lower()
 assert 'os-release'in text and ('group'in text or '组'in text),'explicit fixes for both accepted v5 findings required'
 # Verify archive contents correspond to reviewed unpacked bytes, no extraction.
 archived=[]
 with tarfile.open(archive,'r:gz')as t:
  for m in t:
   parts=Path(m.name).parts;assert parts and parts[0]==d.name and'..'not in parts and not m.name.startswith('/')
   if m.isdir():continue
   assert m.isfile()and len(parts)==2 and parts[1]not in archived;archived.append(parts[1]);f=t.extractfile(m);assert hashlib.file_digest(f,'sha256').hexdigest()==sha(d/parts[1])
 assert set(archived)=={p.name for p in d.iterdir()if p.is_file()}
 out=run/('candidate-'+h['archive_sha256'][:12]);os.umask(0o077);out.mkdir(mode=0o700,exist_ok=True)
 snapshot=out/'reviewed-handoff.json'
 if snapshot.exists():
  previous=json.loads(snapshot.read_text())
  for k in(*FIELDS,'addon_directory','archive','commands','profiles','action_parameters'):assert previous[k]==h[k],'selected contract changed'
 else:snapshot.write_bytes(hpath.read_bytes());snapshot.chmod(0o600)
 record=dict(status='reviewed_candidate_ready',candidate=d.name,pins={k:h[k]for k in FIELDS},handoff=str(snapshot),signed_files=signed,archive_content_files=len(archived),resources=resources(run),services_started=False)
 (out/'selection.json').write_text(json.dumps(record,indent=2));(run/'next-selection.json').write_text(json.dumps(record,indent=2));return record
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('run',type=Path);a=p.parse_args();r=select(a.run);print(json.dumps(r))
