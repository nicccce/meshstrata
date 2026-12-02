#!/usr/bin/env python3
"""Own loopback HTTPS/SQLite + immutable P1 Controller; no Agent, DB injection or host changes."""
import hashlib
import json
import os
from pathlib import Path
import secrets
import socket
import ssl
import subprocess
import sys
import time
import urllib.request
import urllib.error
ROOT = Path('/root/meshstrata')
BASE = '08a79bc87154c67a28fee83468ed5e201fef5a18'
BINARY = ROOT/'.local/stage4-artifacts'/BASE/'meshstrata-controller'
# Digest copied from the independently reviewed P1 manifest, without modifying its artifacts.
EXPECTED = '47bbbfe83a9c557d92fa0b5a1f18826106b917110cdb7db17a574e0326e5921a'

def main():
    candidate = Path(sys.argv[1]).resolve()
    evidence = ROOT/'.local/i04b10'/sys.argv[2]
    evidence.mkdir(mode=0o700)
    assert hashlib.sha256(BINARY.read_bytes()).hexdigest() == EXPECTED
    version = json.loads(subprocess.check_output([str(BINARY),'version']))
    assert version['commit'] == BASE
    (evidence/'binary-version.json').write_text(json.dumps(version,indent=2)+'\n')
    with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as reservation:
        reservation.bind(('127.0.0.1',0)); port = reservation.getsockname()[1]
    origin = f'https://127.0.0.1:{port}'
    keys = evidence/'keys'; state = evidence/'state'; state.mkdir(mode=0o700)
    cfg = {'state_dir':str(state),'log_level':'warn','listen_address':f'127.0.0.1:{port}','secure':{'enable_v2':True,'public_origin':origin,'egress_probes':[f'127.0.0.1:{port}'],'tls_cert_file':str(keys/'web-cert.pem'),'tls_key_file':str(keys/'web-key.pem'),'web_ca_file':str(keys/'web-ca.pem'),'allowed_origins':[origin],'current_key_id':'local','key_files':{'local':str(keys/'master.key')},'bootstrap_file':str(keys/'bootstrap.json'),'control_listen_address':'127.0.0.1:0','controller_url':origin,'server_names':['127.0.0.1']}}
    path = evidence/'controller.json'; path.write_text(json.dumps(cfg)); path.chmod(0o600)
    with (evidence/'controller.log').open('wb') as log:
        subprocess.run([str(BINARY),'prepare-local','-config',str(path)],stdout=log,stderr=log,check=True)
        process = subprocess.Popen([str(BINARY),'run','-config',str(path)],stdout=log,stderr=log)
        try:
            tls = ssl.create_default_context(cafile=str(keys/'web-ca.pem'))
            ready = False
            for _ in range(100):
                if process.poll() is not None: raise RuntimeError('Controller exited before HTTPS readiness')
                try:
                    urllib.request.urlopen(origin+'/healthz',context=tls,timeout=1).close(); ready=True; break
                except urllib.error.HTTPError: ready=True; break
                except (urllib.error.URLError,TimeoutError): time.sleep(.1)
            assert ready
            credentials = {'username':'b10_admin','password':secrets.token_urlsafe(28)}
            subprocess.run([str(BINARY),'initialize-admin','-config',str(path)],input=json.dumps(credentials).encode(),stdout=log,stderr=log,check=True)
            env = dict(os.environ,NODE_EXTRA_CA_CERTS=str(keys/'web-ca.pem'),B10_RUNTIME=str(ROOT/'.local/i04b10'))
            result = subprocess.run(['node',str(candidate/'scripts/integration/i04b10/real.mjs'),str(candidate)],input=json.dumps({'origin':origin,**credentials}).encode(),env=env,timeout=60,capture_output=True)
            (evidence/'adapter.log').write_bytes(result.stdout+result.stderr)
            print(result.stdout.decode(),end=''); print(result.stderr.decode(),end='',file=sys.stderr)
            credentials['password']=''
            return result.returncode
        finally:
            process.terminate()
            try: process.wait(timeout=15)
            except subprocess.TimeoutExpired: process.kill(); process.wait(timeout=5)
if __name__ == '__main__':
    os.umask(0o077)
    try: sys.exit(main())
    except Exception as e:
        print(f'B10 fixture failed: {type(e).__name__} (private fixture retained)',file=sys.stderr); sys.exit(1)
