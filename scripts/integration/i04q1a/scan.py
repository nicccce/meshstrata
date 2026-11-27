#!/usr/bin/env python3
"""Literal/JSON/base64/base64url/hex scan of exact public delivery plus owned logs.
The private input is produced by this run's fixture; secret bytes never print.
"""
import argparse
import base64
import hashlib
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[3]
def main():
    p=argparse.ArgumentParser()
    p.add_argument('--private-root',type=Path,required=True)
    p.add_argument('--public-manifest',type=Path,required=True)
    p.add_argument('--out',type=Path,required=True)
    args=p.parse_args()
    private=args.private_root.resolve()
    secrets=json.loads((private/'private-scan-input.json').read_text())['secrets_base64']
    values=[base64.b64decode(v,validate=True) for v in secrets]
    for pattern in ('a*/state/runtime/api.key','a*/state/runtime/checkpoint.key','controller-keys/master.key','controller-keys/bootstrap-proof','controller-keys/web-key.pem','tls-fixture/key.pem'):
        values += [f.read_bytes() for f in private.glob(pattern)]
    for f in private.glob('a*/state/identity/management-identity.json'):
        values.append(base64.b64decode(json.loads(f.read_text())['key_der'],validate=True))
    for f in private.glob('a*/state/setup/material.json'):
        values.append(json.loads(f.read_text())['private'].encode())
    patterns=set()
    for value in values:
        if len(value)<12:continue
        patterns.update([value,base64.b64encode(value),base64.urlsafe_b64encode(value).rstrip(b'='),value.hex().encode()])
        try:patterns.add(json.dumps(value.decode())[1:-1].encode())
        except UnicodeDecodeError:pass
    files=json.loads(args.public_manifest.read_text())
    assert isinstance(files,list) and len(files)==len(set(files))
    targets=[]
    for name in files:
        f=ROOT/name
        assert not Path(name).is_absolute() and '..' not in Path(name).parts and not f.is_symlink()
        assert not name.startswith(('.local/','agent/integration/t02-artifact/','scripts/integration/t02/','scripts/integration/__pycache__/'))
        targets.append(('public/'+name,f))
    targets += [('owned-log/'+str(f.relative_to(private)),f) for f in private.rglob('*.log')]
    findings=[]
    for label,f in targets:
        raw=f.read_bytes()
        if any(v in raw for v in patterns):findings.append(label)
    result=dict(result='fail' if findings else 'pass',public_files=len(files),owned_logs=len(targets)-len(files),patterns=len(patterns),findings=findings,public_sha256={name:hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in files})
    args.out.write_text(json.dumps(result,indent=2)+'\n');args.out.chmod(0o600)
    print(json.dumps({k:v for k,v in result.items() if k!='public_sha256'}))
    if findings:raise SystemExit(1)
if __name__=='__main__':main()
