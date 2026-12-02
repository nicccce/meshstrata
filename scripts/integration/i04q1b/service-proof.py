#!/usr/bin/env python3
"""Record actual reviewed service/user/binary/permissions in an OWN root.
Run after local.py (its Controller is stopped). This proves ordinary offline
service recovery and local health, not current Controller-ready observation.
"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import time
from instance import target,command,ROOT
p=argparse.ArgumentParser();p.add_argument('name',choices=['ubuntu','alpine']);p.add_argument('output',type=Path);args=p.parse_args()
pid,root=target(args.name);package=ROOT/'.local/i04-batch2-release/linux-amd64'
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
intent=json.loads((root/'etc/meshstrata-node/.meshstrata-installer').read_bytes());assert intent['package']==sha(package/'SHA256SUMS')
def run(*argv,check=True):
    proc=subprocess.run(command(args.name,*argv),capture_output=True,timeout=35)
    if check:assert proc.returncode==0,'isolated service command failed: '+str(argv)
    return proc
def svc(action):return run(*(['systemctl',action,'meshstrata-node'] if args.name=='ubuntu' else ['rc-service','meshstrata-node',action]))
result={}
try:
    svc('start')
    for _ in range(40):
        health=run('su','-s','/bin/sh','meshstrata-node','-c','exec /opt/meshstrata-node/meshstrata-agent healthcheck -config /etc/meshstrata-node/agent.json',check=False)
        if health.returncode==0:break
        time.sleep(.2)
    assert health.returncode==0
    if args.name=='ubuntu':
        status=run('systemctl','show','meshstrata-node','--property=ActiveState,SubState,MainPID,User,Group,ExecStart,FragmentPath,DropInPaths,AmbientCapabilities,CapabilityBoundingSet').stdout.decode()
        version=run('systemctl','--version').stdout.decode()
        assert 'ActiveState=active' in status and 'User=meshstrata-node' in status and 'DropInPaths=\n' in status
    else:
        status=svc('status').stdout.decode();version=run('rc-service','--version').stdout.decode()
    binaries={name:sha(root/'opt/meshstrata-node'/name) for name in ('meshstrata-agent','meshstrata-controller','mihomo')}
    assert all(h==sha(package/name) for name,h in binaries.items())
    permissions={}
    for name in ('etc/meshstrata-node/agent.json','etc/meshstrata-node/trust','etc/meshstrata-node/trust/controller-ca.pem','var/lib/meshstrata-node'):
        s=(root/name).stat();permissions[name]=dict(mode=oct(s.st_mode&0o7777),uid=s.st_uid,gid=s.st_gid)
    result=dict(result='pass',platform=args.name,init_version=version,status=status,health=json.loads(health.stdout),binary_sha256=binaries,mihomo_version=run('/opt/meshstrata-node/mihomo','-v').stdout.decode(),permissions=permissions,context='ordinary offline service start and local health after acceptance Controller stopped; does not assert Controller ready',openssl_present=bool(run('/bin/sh','-c','command -v openssl',check=False).returncode==0))
finally:
    svc('stop')
    assert run('/opt/meshstrata-node/meshstrata-agent','healthcheck','-config','/etc/meshstrata-node/agent.json',check=False).returncode!=0
    result['stopped_after_proof']=True
args.output.write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(dict(result=result['result'],platform=args.name,evidence=str(args.output))))
