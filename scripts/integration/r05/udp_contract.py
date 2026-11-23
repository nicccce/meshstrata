#!/usr/bin/env python3
"""Locked-kernel SS TCP-only regression on owned build-host loopback sockets."""
import argparse
import base64
import contextlib
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import tempfile
import time

ROOT = Path(__file__).resolve().parents[3]
GO = '''package main
import("encoding/json";"os";"github.com/nicccce/meshstrata/internal/mihomo")
func main(){var in struct{Entry mihomo.Entry;Socket string};if err:=json.NewDecoder(os.Stdin).Decode(&in);err!=nil{panic(err)};cfg,_,err:=mihomo.Generate([]mihomo.Entry{in.Entry},mihomo.DNS{Enable:false,EnhancedMode:"normal",DefaultNameserver:[]string{"127.0.0.1"},Nameserver:[]string{"127.0.0.1"}},in.Socket,[]string{"MATCH,REJECT"});if err!=nil{panic(err)};if err=json.NewEncoder(os.Stdout).Encode(cfg);err!=nil{panic(err)}}
'''

def save(path, value):
    path.write_bytes(value if isinstance(value, bytes) else json.dumps(value, indent=2).encode())
    path.chmod(0o600)


def owns_tcp(pid, port):
    proc = Path('/proc')/str(pid)
    inodes = set()
    for fd in (proc/'fd').iterdir():
        with contextlib.suppress(OSError):
            link = os.readlink(fd)
            if link.startswith('socket:['): inodes.add(link[8:-1])
    for transport in ('tcp', 'tcp6'):
        for line in (proc/'net'/transport).read_text().splitlines()[1:]:
            row = line.split()
            if row[3] == '0A' and int(row[1].rsplit(':', 1)[1], 16) == port and row[9] in inodes:
                return True
    return False


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--mihomo', required=True, type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    kernel = args.mihomo.resolve()
    expected = json.loads((ROOT/'scripts/compat/mihomo/version-lock.json').read_text())['binary_sha256']
    assert hashlib.sha256(kernel.read_bytes()).hexdigest() == expected
    root = ROOT/'.local/r05'/('udp-'+dt.datetime.now(dt.timezone.utc).strftime('%Y%m%d-%H%M%S'))
    root.mkdir(parents=True, mode=0o700)
    password = base64.b64encode(os.urandom(16)).decode()
    api = secrets.token_urlsafe(32)
    env = dict(os.environ, CGO_ENABLED='0', GOMAXPROCS='1', GOCACHE=str(ROOT/'.local/cache/go'), GOTMPDIR=str(ROOT/'.local/cache/go-tmp'))
    rows = []
    with tempfile.TemporaryDirectory(prefix='mr05udp-') as scratch, socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as held:
        runtime = Path(scratch)
        held.bind(('127.0.0.1', 0))
        port = held.getsockname()[1]
        source = root/'render.go'
        source.write_text(GO); source.chmod(0o600)
        entry = dict(NodeID='node', ListenerID='listener', IdentityID='identity', Protocol='ss2022', Address='127.0.0.1', Port=port, BusinessUDP=False, Cipher='2022-blake3-aes-128-gcm', Password=password)
        render = subprocess.run(['flock', str(ROOT/'.local/cache/backend-check.lock'), 'go', 'run', str(source)], cwd=ROOT, input=json.dumps(dict(Entry=entry, Socket=str(runtime/'a.sock'))).encode(), capture_output=True, env=env, timeout=90)
        save(root/'render.log', render.stderr)
        assert render.returncode == 0, 'producer helper failed'
        cfg = json.loads(render.stdout)
        assert cfg['listeners'][0].get('udp') is False, 'producer must emit udp=false'
        for mode in ('legacy-omitted', 'producer-explicit'):
            folder = root/mode; folder.mkdir(mode=0o700)
            data = json.loads(json.dumps(cfg))
            ipc = runtime/('a.sock' if mode == 'legacy-omitted' else 'b.sock')
            data['external-controller-unix'] = str(ipc); data['secret'] = api
            if mode == 'legacy-omitted': del data['listeners'][0]['udp']
            path = folder/'config.json'; save(path, data)
            argv = [str(kernel), '-d', str(folder), '-f', str(path)]
            with (folder/'kernel.log').open('wb') as output:
                process = subprocess.Popen(argv, stdout=output, stderr=output, env=env)
                identity = Path('/proc/%d/stat'%process.pid).read_text().split()[21]
                listening = False
                try:
                    deadline = time.monotonic()+3
                    while time.monotonic() < deadline and process.poll() is None:
                        listening = owns_tcp(process.pid, port)
                        if listening: break
                        time.sleep(.05)
                    rows.append(dict(mode=mode, owned_tcp_listening=listening, kernel_alive=process.poll() is None, config_sha256=hashlib.sha256(path.read_bytes()).hexdigest()))
                finally:
                    if process.poll() is None:
                        assert Path('/proc/%d/stat'%process.pid).read_text().split()[21] == identity
                        assert Path('/proc/%d/cmdline'%process.pid).read_bytes().rstrip(b'\0').split(b'\0') == [v.encode() for v in argv]
                        process.terminate()
                        try: process.wait(10)
                        except subprocess.TimeoutExpired: process.kill(); process.wait(3)
                    if ipc.exists():
                        assert str(ipc) not in Path('/proc/net/unix').read_text()
                        ipc.unlink()
    patterns = set()
    for value in (password, api):
        raw = value.encode()
        patterns.update([raw, base64.b64encode(raw), base64.urlsafe_b64encode(raw).rstrip(b'='), raw.hex().encode(), json.dumps(value)[1:-1].encode()])
    logs = list(root.rglob('*.log'))
    assert all(not any(p in f.read_bytes() for p in patterns) for f in logs), 'private log secret finding'
    result = dict(kernel_sha256=expected, producer_sha256=hashlib.sha256((ROOT/'internal/mihomo/config.go').read_bytes()).hexdigest(), rows=rows, log_scan=dict(files=len(logs), patterns=len(patterns), findings=0), cleanup='owned PIDs stopped and IPC directory removed')
    save(root/'result.json', result)
    print(json.dumps(dict(private_root=str(root), **result)))
    assert all(r['kernel_alive'] for r in rows) and not rows[0]['owned_tcp_listening'] and rows[1]['owned_tcp_listening'], 'contrast failed'

if __name__ == '__main__': main()
