#!/usr/bin/env python3
import base64,hashlib,json,os,sys
from pathlib import Path
sys.dont_write_bytecode=True
from environment import ROOT,owned
run=owned(Path(sys.argv[1]));patterns=[];secrets=[]
for folder in ('journey1','journey2','journey3'):
 p=run/folder
 if(p/'browser/browser-secrets.json').exists():secrets.extend(base64.b64decode(s)for s in json.loads((p/'browser/browser-secrets.json').read_text())['secrets_base64'])
 if(p/'browser-input.json').exists():secrets.append(json.loads((p/'browser-input.json').read_text())['password'].encode())
 for f in (p/'browser').glob('url-*.txt'):
  b=f.read_bytes();secrets.extend([b,b.rsplit(b'/',1)[-1]])
 for f in p.glob('full-*.json'):
  for v in json.loads(f.read_text()).get('proxies',[]):
   if v.get('uuid'):secrets.append(v['uuid'].encode())
 for f in (p/'browser').glob('*-node-setup.input'):
  b=json.loads(f.read_text()).get('enrollment_token');
  if b:secrets.append(b.encode())
for name in ('ubuntu','alpine'):
 root=run/(name+'-root')
 for f,key in [('var/lib/meshstrata-node/setup/material.json','private'),('var/lib/meshstrata-node/identity/management-identity.json','key_der')]:
  p=root/f
  if p.exists():secrets.append(json.loads(p.read_text())[key].encode())
proof=json.loads((run/'recovery-copy.json').read_text());old=Path(proof['source'])
for name,files in proof['product_files'].items():
 for relative,digest in files.items():assert hashlib.sha256((old/(name+'-root')/relative).read_bytes()).hexdigest()==digest,'old source evidence changed'
for b in secrets:
 if b:patterns.extend([b,base64.b64encode(b),b.hex().encode()])
logs=set(run.rglob('*.log'));findings=[str(p.relative_to(run))for p in logs if p.is_file()and any(b in p.read_bytes()for b in patterns)]
assert not findings,'private log findings; no values printed'
for name in ('ubuntu','alpine'):
 marker=run/(name+'-root/.rel-cgroup');assert marker.exists()and not Path(marker.read_text().strip()).exists(),'owned cgroup survived'
roots={str(run/(name+'-root'))for name in ('ubuntu','alpine')};live=[]
for p in Path('/proc').iterdir():
 if not p.name.isdigit():continue
 try:
  if os.readlink(p/'root')in roots:live.append(p.name)
 except OSError:pass
assert not live,'owned root process survived'
(run/'postcheck.json').write_text(json.dumps(dict(result='pass',private_log_files=len(logs),patterns=len(patterns),findings=findings,old_source_product_bytes_unchanged=True,owned_cgroups_absent=True,owned_root_processes_absent=True),indent=2)+'\n')
print('postcheck pass: old source product bytes unchanged; own cgroups/processes absent; private logs contain no tested secret values')
