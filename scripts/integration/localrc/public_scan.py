#!/usr/bin/env python3
"""Scan exact public RC delivery using actual secrets from this task's OWN data.
Only counts/filenames are public; patterns never leave a private temporary file.
"""
import base64,hashlib,json,re,subprocess,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];BASE=ROOT/'.local/localrc'
def main():
 text=set();binary=set()
 def add(b,raw=False):
  if len(b)<16:return
  if raw:binary.add(b)
  for value in [base64.b64encode(b),base64.urlsafe_b64encode(b).rstrip(b'='),b.hex().encode()]:text.add(value)
  if all(32<=v<127 for v in b):text.add(b)
 def walk(v,key=''):
  if isinstance(v,dict):
   for k,x in v.items():walk(x,k)
  elif isinstance(v,list):
   for x in v:walk(x,key)
  elif isinstance(v,str) and any(n in key.lower() for n in ['password','token','private','uuid','secret']):
   add(v.encode())
   for m in re.findall(rb'-----BEGIN [^-]*PRIVATE KEY-----\s*(.*?)-----END [^-]*PRIVATE KEY-----',v.encode(),re.S):
    add(re.sub(rb'\s',b'',m))
 for p in (BASE/'work').rglob('*'):
  if not p.is_file() or p.is_symlink():continue
  if p.name in ['recovery.key','master.key','checkpoint.key','api.key']:add(p.read_bytes(),True)
  if p.suffix=='.json' and p.stat().st_size<4<<20:
   try:walk(json.loads(p.read_bytes()))
   except (ValueError,UnicodeDecodeError):pass
 for p in (BASE/'signing').glob('*.pem'):
  raw=p.read_bytes();add(raw)
  body=re.sub(rb'-----[^\n]+-----|\s',b'',raw);add(body)
 public=[]
 def include(p):
  if p.is_dir():public.extend(x for x in p.rglob('*') if x.is_file())
  else:public.append(p)
 pins=json.loads((BASE/'build-result-rc4.json').read_text());include(Path(pins['directory']));include(Path(pins['archive']));include(ROOT/'.local/localrc-delivery/REVIEW-PINS.json');include(ROOT/'.local/localrc-delivery/REVIEW-PINS.json.sig')
 for p in (ROOT/'scripts/integration/localrc').rglob('*'):
  if p.is_file() and '__pycache__' not in p.parts:public.append(p)
 for rel in ['scripts/release/rc-entry','scripts/release/package-localrc.py','scripts/release/package-recovery.py','documents/deployment/LOCAL-RC.md'] :include(ROOT/rel)
 public=sorted(set(public));assert all(not p.is_symlink() for p in public)
 with tempfile.TemporaryDirectory(prefix='secret-scan-',dir=BASE) as tmp:
  pattern=Path(tmp)/'patterns';pattern.write_bytes(b'\n'.join(sorted(text))+b'\n');pattern.chmod(0o600)
  proc=subprocess.run(['rg','--no-ignore','--hidden','-a','-l','-F','-f',str(pattern),*map(str,public)],capture_output=True,timeout=180)
  assert proc.returncode in (0,1),'scan tool failed'
  findings=proc.stdout.decode().splitlines()
 # Raw randomly generated 32-byte key files as well as encoded text forms.
 for p in public:
  raw=p.read_bytes()
  if any(b in raw for b in binary):findings.append(str(p))
 record=dict(result='pass' if not findings else 'fail',public_files=len(public),text_patterns=len(text),binary_patterns=len(binary),findings=sorted(set(findings)),scope='all final RC4 package files and transfer archive, signed public review receipt, new delivery code/runbook/integration evidence; own generated key/private JSON patterns only; actual transient sessions/passwords/enrollment/URL values additionally scanned in-process per run')
 (BASE/'public-scan.json').write_text(json.dumps(record,indent=2)+'\n');print(json.dumps(record))
 assert not findings
if __name__=='__main__':main()
