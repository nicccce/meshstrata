#!/usr/bin/env python3
"""Refuse a foreign init override in an otherwise installed OWN instance."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
from instance import target,command,ROOT
p=argparse.ArgumentParser();p.add_argument('name',choices=['ubuntu','alpine']);p.add_argument('output',type=Path);args=p.parse_args()
_,root=target(args.name);package=ROOT/'.local/i04-batch2-release/linux-amd64';sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
cfg=json.loads((root/'etc/meshstrata-node/agent.json').read_bytes());controller=json.loads((ROOT/'.local/i04q1b'/(args.name+'-final')/'controller.json').read_bytes())
paths=[root/'var/lib/meshstrata-node/setup/material.json',root/'var/lib/meshstrata-node/identity/management-identity.json',root/'etc/meshstrata-node/agent.json']
before={str(p):sha(p) for p in paths}
if args.name=='ubuntu':
    parent=root/'etc/systemd/system/meshstrata-node.service.d';assert not parent.exists();parent.mkdir();override=parent/'q1b-test.conf';data=b'[Service]\nEnvironment=Q1B_TEST_OVERRIDE=1\n'
else:
    parent=None;override=root/'etc/conf.d/meshstrata-node';assert not override.exists();data=b'Q1B_TEST_OVERRIDE=1\n'
override.write_bytes(data)
try:
    flags=['--trust-key','/trusted/release.pub','--trust-key-sha256',sha(package/'review-key.pub'),'--installer-sha256',sha(package/'meshstrata-installer'),'--controller',cfg['control']['controller_url'],'--ca-file','/trusted/controller-ca.pem','--ca-fingerprint',cfg['control']['ca_fingerprint'],'--api-endpoint',controller['listen_address'],'--protect-endpoint','127.0.0.1:1999','--approve-local-policy','--input-stdin']
    proc=subprocess.run(command(args.name,'/bin/sh','-c','exec sh /offline/install.sh "$@" < /secure/node-setup.input','--',*flags),capture_output=True,timeout=40)
    assert proc.returncode!=0 and b'INSTALL_EXISTING_RESOURCE_CONFLICT' in proc.stderr
    assert override.read_bytes()==data and all(sha(Path(p))==h for p,h in before.items())
finally:
    override.unlink()
    if parent:parent.rmdir();subprocess.run(command(args.name,'systemctl','daemon-reload'),check=True,capture_output=True,timeout=15)
args.output.write_text(json.dumps(dict(result='pass',platform=args.name,check='foreign_init_override_refused_without_changing_identity_material_policy_or_override'),indent=2)+'\n')
print(json.dumps(dict(result='pass',platform=args.name,evidence=str(args.output))))
