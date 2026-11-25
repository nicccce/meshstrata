#!/usr/bin/env python3
"""Final post-audit scan includes helper logs created after per-case collection."""
import base64,hashlib,json,pathlib
from preflight import ROOT,write,record_stage
entries=json.loads((ROOT/'.local/t03-r06-index.json').read_text());record_stage(pathlib.Path(entries[0]['root']),'final_local_scan.py');patterns=set()
def add(raw):
 if isinstance(raw,str):
  patterns.add(json.dumps(raw)[1:-1].encode());raw=raw.encode()
 if len(raw)<6:return
 patterns.update((raw,raw.strip(),base64.b64encode(raw),base64.urlsafe_b64encode(raw),base64.urlsafe_b64encode(raw).rstrip(b'='),raw.hex().encode()))
for entry in entries:
 root=pathlib.Path(entry['root'])
 for pattern_file in root.glob('host*-secret-patterns.json'):
  patterns.update(base64.b64decode(v) for v in json.loads(pattern_file.read_text()))
 for value in json.loads((root/'aggregate-secrets.json').read_text()):
  if value and len(value)>=6:add(value)
 for p in root.rglob('*.pem'):
  raw=p.read_bytes()
  if b'PRIVATE KEY' in raw:add(raw);add(raw.decode())
rows=[];findings=[]
for entry in entries:
 root=pathlib.Path(entry['root']);logs=list(root.rglob('*.log'))+list(root.rglob('*error*.txt'));hashes={}
 for p in logs:
  raw=p.read_bytes();matches=sum(pattern in raw for pattern in patterns)
  if matches:findings.append(dict(phase=entry['phase'],path=str(p),matches=matches))
  hashes[str(p.relative_to(root))]=hashlib.sha256(raw).hexdigest()
 rows.append(dict(phase=entry['phase'],logFiles=len(logs),findings=sum(x['matches'] for x in findings if x['phase']==entry['phase']),sha256=hashes))
preparation_root=ROOT/'.local/t03-r06-tool-preparation';preparation_files=[]
preparation_runs=json.loads((preparation_root/'preparation-runs.json').read_text())
failed_roots=[pathlib.Path(e['root']) for e in preparation_runs if any(e['sshExits'])]
preparation_paths=list(preparation_root.iterdir())+[p for root in failed_roots for p in root.rglob('*') if p.is_file() and p.suffix in ('.log','.txt')]
for p in sorted(preparation_paths):
 if not p.is_file():continue
 raw=p.read_bytes();matches=sum(pattern in raw for pattern in patterns)
 if matches:findings.append(dict(phase='tool-preparation',path=str(p),matches=matches))
 preparation_files.append(dict(path=str(p),sha256=hashlib.sha256(raw).hexdigest(),bytes=len(raw)))
write(preparation_root/'final-scan.json',dict(files=preparation_files,secretPatterns=len(patterns),findings=[v for v in findings if v['phase']=='tool-preparation']))
result=dict(logFiles=sum(r['logFiles'] for r in rows),secretPatterns=len(patterns),findings=findings,phases=rows,preparationFiles=len(preparation_files),scope='Preparation helper sources/results plus all local helper logs after every product, collect, proof, host-state and audit subprocess finished; literal/JSON/base64/base64url/hex plus local private PEM')
write(pathlib.Path(entries[0]['root'])/'post-audit-local-log-scan.json',result);print(json.dumps({k:v for k,v in result.items() if k!='phases'}));assert not findings,'post-audit helper log secret finding'
