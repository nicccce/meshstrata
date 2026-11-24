#!/usr/bin/env python3
"""Final post-audit scan includes helper logs created after per-case collection."""
import base64,hashlib,json,pathlib
from preflight import ROOT,write
entries=json.loads((ROOT/'.local/t03-r03-index.json').read_text());patterns=set()
def add(raw):
 if isinstance(raw,str):
  patterns.add(json.dumps(raw)[1:-1].encode());raw=raw.encode()
 if len(raw)<6:return
 patterns.update((raw,raw.strip(),base64.b64encode(raw),base64.urlsafe_b64encode(raw),base64.urlsafe_b64encode(raw).rstrip(b'='),raw.hex().encode()))
for entry in entries:
 root=pathlib.Path(entry['root'])
 for value in json.loads((root/'aggregate-secrets.json').read_text()):
  if value and len(value)>=6:add(value)
 for p in root.rglob('*.pem'):
  raw=p.read_bytes()
  if b'PRIVATE KEY' in raw:add(raw);add(raw.decode())
rows=[];findings=[]
for entry in entries:
 root=pathlib.Path(entry['root']);logs=list(root.rglob('*.log'));hashes={}
 for p in logs:
  raw=p.read_bytes();matches=sum(pattern in raw for pattern in patterns)
  if matches:findings.append(dict(phase=entry['phase'],path=str(p),matches=matches))
  hashes[str(p.relative_to(root))]=hashlib.sha256(raw).hexdigest()
 rows.append(dict(phase=entry['phase'],logFiles=len(logs),findings=sum(x['matches'] for x in findings if x['phase']==entry['phase']),sha256=hashes))
result=dict(logFiles=sum(r['logFiles'] for r in rows),secretPatterns=len(patterns),findings=findings,phases=rows,scope='All local helper logs after every product, collect, proof, host-state and audit subprocess finished; literal/JSON/base64/base64url/hex plus local private PEM')
write(pathlib.Path(entries[0]['root'])/'post-audit-local-log-scan.json',result);print(json.dumps({k:v for k,v in result.items() if k!='phases'}));assert not findings,'post-audit helper log secret finding'
