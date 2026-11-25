#!/usr/bin/env python3
"""Scan exact proposed delivery files against recorded secrets/private material."""
import base64,hashlib,json,pathlib
from preflight import ROOT,IDENTITY,write,record_stage
entries=json.loads((ROOT/'.local/t03-r06-index.json').read_text());record_stage(pathlib.Path(entries[0]['root']),'scan_delivery.py');patterns=set();values={IDENTITY};private_files=0
for entry in entries:
 root=pathlib.Path(entry['root']);values.update(json.loads((root/'aggregate-secrets.json').read_text()))
 for pattern_file in root.glob('host*-secret-patterns.json'):
  patterns.update(base64.b64decode(v) for v in json.loads(pattern_file.read_text()))
 for p in root.rglob('*.pem'):
  raw=p.read_bytes()
  if b'PRIVATE KEY' not in raw:continue
  private_files+=1;patterns.update((raw,raw.strip(),base64.b64encode(raw),base64.urlsafe_b64encode(raw),base64.urlsafe_b64encode(raw).rstrip(b'='),raw.hex().encode(),json.dumps(raw.decode())[1:-1].encode()))
 # Public delivery must also omit both actual machine addresses and SSH identity.
 values.update(json.loads((root/'mapping.json').read_text())['ips'])
for value in values:
 if not value or len(value)<6:continue
 raw=value.encode();patterns.update((raw,raw.strip(),base64.b64encode(raw),base64.urlsafe_b64encode(raw),base64.urlsafe_b64encode(raw).rstrip(b'='),raw.hex().encode(),json.dumps(value)[1:-1].encode()))
paths=[p for p in pathlib.Path(__file__).parent.iterdir() if p.is_file()]+[ROOT/'documents/backend-delivery'/name for name in ('T03-R06.md','T03-R06-evidence.json','会话登记.md','阶段3交接.md')]+[ROOT/'documents'/name for name in ('Meshstrata_开发日志.md','Meshstrata_剩余开发流程_v1.0.md')]
findings=[]
for p in paths:
 raw=p.read_bytes();matches=sum(pattern in raw for pattern in patterns)
 if matches:findings.append(dict(path=str(p.relative_to(ROOT)),matches=matches))
result=dict(files=len(paths),secretPatterns=len(patterns),privateKeyFiles=private_files,findings=findings,scope='exact delivery files; recorded secrets and private PEM literal/JSON/base64/base64url/hex; actual host addresses excluded',fileSHA256={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths})
permission_rows=[]
preparation_runs=json.loads((ROOT/'.local/t03-r06-tool-preparation/preparation-runs.json').read_text())
failed_roots=[pathlib.Path(e['root']) for e in preparation_runs if any(e['sshExits'])]
for root in [*[pathlib.Path(e['root']) for e in entries],*failed_roots,ROOT/'.local/t03-r06-tool-preparation']:
 all_paths=[root,*root.rglob('*')];assert all(not p.is_symlink() for p in all_paths)
 files=[p for p in all_paths if p.is_file()];dirs=[p for p in all_paths if p.is_dir()]
 assert all(p.stat().st_mode & 0o777==0o600 for p in files),'private file mode'
 assert all(p.stat().st_mode & 0o777==0o700 for p in dirs),'private directory mode'
 permission_rows.append(dict(root=str(root),files=len(files),directories=len(dirs),allFiles0600=True,allDirectories0700=True))
result['privateEvidencePermissions']=permission_rows
write(pathlib.Path(entries[0]['root'])/'delivery-secret-scan.json',result);print(json.dumps({k:v for k,v in result.items() if k!='fileSHA256'}))
assert not findings,'proposed delivery contains recorded secret material'
