#!/usr/bin/env python3
"""Private SSH transport and read-only host inventory for T03 (no credentials in output)."""
import datetime, hashlib, json, os, pathlib, re, subprocess, sys, time
ROOT=pathlib.Path(__file__).resolve().parents[3]
COMMIT=os.environ['MESHSTRATA_PRODUCT_COMMIT']
assert COMMIT=='e39ec2f4ca23a9d5f4a08aba421f34b18c93e4bd'
assert re.fullmatch(r'[0-9a-f]{40}',COMMIT),'full product commit required'
ART=ROOT/'.local/stage3-artifacts'/COMMIT
SERVER_NOTES=(ROOT/'.local/test-servers.md').read_text()
IPS=list(dict.fromkeys(re.findall(r'\b(?:\d{1,3}\.){3}\d{1,3}\b',SERVER_NOTES)))
IDENTITY=str(pathlib.Path(re.search(r'-i\s+(\S+)',SERVER_NOTES).group(1)).expanduser())
assert len(IPS)==2
SSH=['ssh','-i',IDENTITY,'-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=10']

def ssh(i,command,data=None,timeout=45):
    try:
        return subprocess.run(SSH+['root@'+IPS[i],command],input=data,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        return subprocess.CompletedProcess([],124,exc.stdout or b'',(exc.stderr or b'')+b'\nSSH operation timed out\n')

def write(p,b):
    p.write_bytes(b if isinstance(b,bytes) else json.dumps(b,indent=2).encode());p.chmod(0o600)

def record_stage(local,name):
    folder=local/'stage-tool-sha256';folder.mkdir(mode=0o700,exist_ok=True)
    sources=list(pathlib.Path(__file__).parent.glob('*.py'))+list((ROOT/'scripts/integration/t03').glob('*.py'))+[ROOT/'scripts/integration/i03c/local.py']
    now=datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S.%fZ')
    snapshot=folder/(name+'-'+now+'-source');snapshot.mkdir(mode=0o700)
    for p in sources:write(snapshot/(p.parent.name+'-'+p.name),p.read_bytes())
    write(folder/(name+'-'+now+'.json'),dict(stage=name,utc=now,product_commit=COMMIT,sha256={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sources}))

if len(sys.argv)>1:
    candidate=pathlib.Path(sys.argv[1])
    if candidate.is_dir() and (candidate/'mapping.json').exists():record_stage(candidate,pathlib.Path(sys.argv[0]).name)

def main():
    os.umask(0o077)
    runid=datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%d-%H%M%S')
    local=ROOT/'.local'/('meshstrata-t03-r06-'+runid);local.mkdir(mode=0o700)
    remote='/root/ms-t03-r06-'+runid
    write(local/'mapping.json',dict(ips=IPS,remote=remote,commit=COMMIT))
    record_stage(local,'preflight.py')
    p=subprocess.run(['sha256sum','-c','SHA256SUMS'],cwd=ART,capture_output=True);assert p.returncode==0 and p.stdout.count(b': OK')==9
    write(local/'local-artifact-hashes.txt',p.stdout+p.stderr)
    assert (ART/'COMMIT').read_text().strip()==COMMIT
    expected={'meshstrata-controller':'2c7def912c8d2858d47f4f89cc83e95a8de53ef9836f63b6205770572aa15e2d','meshstrata-agent':'2c024d31a75ed8a066a3532f322f53b1c031b3c2989b52a5b7bc5b8026497dae','mihomo':'19cbe7ba1523a92ed2d0a30716ea093de57db05b7844db23de2b9c21fd7a1afa'}
    assert all(hashlib.sha256((ART/name).read_bytes()).hexdigest()==digest for name,digest in expected.items()),'fixed authorized artifact digest differs'
    for name in ['controller','agent']:
        v=json.loads(subprocess.check_output([str(ART/('meshstrata-'+name)),'version']));assert COMMIT in v.values();write(local/('local-'+name+'-version.json'),v)
    command='''set -eu
id
hostname
cat /etc/os-release
uname -a
date
cat /proc/1/comm
cat /etc/resolv.conf
date '+OFFSET=%z'
cat /proc/sys/kernel/random/boot_id
systemctl list-units --type=service --state=running --no-pager 2>/dev/null || rc-status -a
date -u '+%Y-%m-%dT%H:%M:%SZ'
cat /proc/meminfo
cat /proc/vmstat
 df -Pk /root /tmp
ip -j address 2>/dev/null || ip address
ip route
ss -lntup 2>/dev/null || netstat -lntup
ps -eo pid,ppid,lstart,args 2>/dev/null || ps w
for t in python3 curl openssl ss tcpdump sha256sum timeout; do command -v "$t" || true; done
printf 'SSH_SOURCE=%s\n' "$SSH_CONNECTION"
'''
    results=[]
    for i in range(2):
        p=ssh(i,command);write(local/('host%d-before.txt'%i),p.stdout+p.stderr)
        summary=dict(host='AB'[i],ssh_exit=p.returncode)
        if p.returncode==0:
            s=p.stdout.decode();summary.update(os=re.search(r'^PRETTY_NAME=(.*)$',s,re.M).group(1).strip('"'),mem_kib=int(re.search(r'MemTotal:\s+(\d+)',s).group(1)),inventory='private saved')
        results.append(summary)
    write(local/'preflight.json',results)
    offsets=[]
    for i in range(2):
        raw=(local/('host%d-before.txt'%i)).read_text()
        found=re.search(r'^OFFSET=([+-][0-9]{4})$',raw,re.M)
        if found: offsets.append(dict(host='AB'[i],timezone_offset=found[1]))
    write(local/'clock-readonly-final.json',offsets)
    samples=[]
    for i in range(2):
        t0=time.time_ns();p=ssh(i,"python3 -c 'import time; print(time.time_ns())'");t1=time.time_ns();assert p.returncode==0
        remote_ns=int(p.stdout);samples.append(dict(host='AB'[i],rtt_ms=(t1-t0)/1e6,remote_minus_local_lower_ms=(remote_ns-t1)/1e6,remote_minus_local_upper_ms=(remote_ns-t0)/1e6,remote_minus_local_midpoint_ms=(remote_ns-(t0+t1)/2)/1e6))
    write(local/'clock-skew.json',samples)
    print(json.dumps(dict(private_root=str(local),hosts=results)))
if __name__=='__main__':main()
