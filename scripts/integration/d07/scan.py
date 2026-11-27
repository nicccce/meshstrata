#!/usr/bin/env python3
"""Scan exact public bytes and private process logs against actual D07 secrets.

Raw secrets/patterns remain private. Unknown/unrecorded secrets are not covered.
"""
import base64
import contextlib
import hashlib
import json
from pathlib import Path
import subprocess

ROOT=Path(__file__).resolve().parents[3]
PRIVATE=ROOT/'.local/d07'
SENSITIVE={'password','secret','token','csrf_token','download_url','uuid','data','private_key','reality-private-key'}


def main():
    values=set()
    def visit(v, key=''):
        if isinstance(v,dict):
            for k,x in v.items():visit(x,k)
        elif isinstance(v,list):
            for x in v:visit(x,key)
        elif isinstance(v,str) and key.lower() in SENSITIVE and len(v)>=8:
            values.add(v.encode())
            if key=='download_url':values.add(v.rsplit('/',1)[-1].encode())
    for run in ['peer-01','outage-01']:
        root=PRIVATE/run
        for p in root.rglob('*.json'):
            with contextlib.suppress(ValueError):visit(json.loads(p.read_bytes()))
        for p in root.glob('*http-private.jsonl'):
            for line in p.read_text().splitlines():
                v=json.loads(line);visit(v)
                if v.get('body_base64'):
                    with contextlib.suppress(ValueError):visit(json.loads(base64.b64decode(v['body_base64'])))
                if v.get('path','').startswith('/s/'):
                    values.add(v['path'].encode());values.add(v['path'].rsplit('/',1)[-1].encode())
        for p in root.rglob('*.pem'):values.add(p.read_bytes().strip())
        for p in root.glob('business-materials/x.pem'):
            raw=subprocess.check_output(['openssl','pkey','-in',str(p),'-outform','DER'],stderr=subprocess.DEVNULL)[-32:]
            values.update([raw,base64.urlsafe_b64encode(raw).rstrip(b'=')])
    patterns=set()
    for raw in values:
        if len(raw)<8:continue
        patterns.update([raw,base64.b64encode(raw),base64.urlsafe_b64encode(raw),base64.urlsafe_b64encode(raw).rstrip(b'='),raw.hex().encode()])
        with contextlib.suppress(UnicodeDecodeError):patterns.add(json.dumps(raw.decode())[1:-1].encode())
    # Include cookies captured by the actual HTTP helper's completed scans.
    for p in PRIVATE.glob('*/scan-patterns.json'):
        patterns.update(base64.b64decode(x) for x in json.loads(p.read_text()))
    for p in PRIVATE.glob('*/continuation-scan-patterns.json'):
        patterns.update(base64.b64decode(x) for x in json.loads(p.read_text()))
    public=[ROOT/'documents/backend-delivery/D07.md',ROOT/'documents/backend-delivery/D07-evidence.json',*sorted((ROOT/'scripts/integration/d07').glob('*'))]
    logs=[p for run in ['peer-01','outage-01','negative-01'] for p in (PRIVATE/run).rglob('*.log')]
    logs+=list(PRIVATE.glob('*driver.log'))
    checked=[];findings=[]
    for p in public+logs:
        if not p.is_file():continue
        raw=p.read_bytes()
        hits=sum(x in raw for x in patterns)
        checked.append(dict(path=str(p),sha256=hashlib.sha256(raw).hexdigest(),bytes=len(raw),pattern_hits=hits))
        if hits:findings.append(dict(path=str(p),patterns=hits))
    result=dict(patterns=len(patterns),actual_secret_values=len(values),public_files=sum(p.is_file() for p in public),
                private_logs=len(logs),findings=findings,files=checked,
                limit='literal, JSON, base64, base64url padded/unpadded, hex of recorded actual materials only')
    (PRIVATE/'delivery-scan.json').write_text(json.dumps(result,indent=2))
    print(json.dumps({k:v for k,v in result.items() if k!='files'}))
    assert not findings,'recorded secret matched a delivery or process log'


if __name__=='__main__':main()
