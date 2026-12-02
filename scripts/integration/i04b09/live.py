#!/usr/bin/env python3
"""Real HTTPS Controller + embedded production UI; no mock API or SQL writes.
Stops at the independent installer/platform responsibility boundary.
"""
import argparse
import contextlib
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location('b09_journey',ROOT/'scripts/integration/i04journey/local.py')
journey = importlib.util.module_from_spec(spec); spec.loader.exec_module(journey)
p = argparse.ArgumentParser(); p.add_argument('--approved-trust',type=Path,required=True); p.add_argument('--controller',type=Path,required=True); p.add_argument('--output',type=Path,required=True); a = p.parse_args()
os.umask(0o077); a.output.mkdir(parents=True,mode=0o700,exist_ok=False); out = a.output.resolve()
run = journey.Journey(out,a.controller.resolve(),ROOT/'.local/stage4-artifacts/5017722fda7b5f7b6623829da21b4ca62a2570aa/meshstrata-agent',ROOT/'.local/stage1-artifacts/mihomo')
run.echo = '127.0.0.1:%d'%journey.lib.port()
result = {'passed':False,'scope':'Actual controller + embedded UI only; no real host installation or platform acceptance'}
try:
 run.start_controller()
 served, _, _ = run.http.raw('GET','/',authenticated=False)
 result['served_index_sha256'] = hashlib.sha256(served).hexdigest()
 result['built_index_sha256'] = hashlib.sha256((ROOT/'controller/internal/webui/dist/index.html').read_bytes()).hexdigest()
 assert result['served_index_sha256'] == result['built_index_sha256'], 'served embedded index differs from final build' 
 key = ROOT/'.local/i04b09/review-key.pub'
 assert key.is_file(), 'local review package key missing'
 approved = json.loads(a.approved_trust.read_text())
 assert hashlib.sha256(key.read_bytes()).hexdigest()==approved['signer_key_sha256'], 'test key differs from independent approval fixture'
 installer_hash = approved['installer_sha256']
 # Local fixture public key is explicitly identified as acceptance-only, not production trust.
 metadata = dict(root=str(ROOT),output=str(out),origin=run.origin,password=run.password,username='admin',web_cert_file=str(out/'browser-tls/web-cert.pem'),pool_first=run.pool(),reality_port=journey.lib.port(),canary_port=int(run.echo.rsplit(':',1)[1]),denied_port=journey.lib.port(),review_key_file=str(key),review_key_sha256=approved['signer_key_sha256'],installer_sha256=installer_hash,management_ca_file='/media/trusted/controller-ca.pem')
 journey.lib.write(out/'browser-input.json',metadata)
 env = dict(os.environ,LD_LIBRARY_PATH=str(ROOT/'.local/browser-check/libs/usr/lib/x86_64-linux-gnu'),FONTCONFIG_FILE=str(ROOT/'.local/browser-check/fonts.conf'))
 cp = subprocess.run(['node',str(Path(__file__).with_name('live-browser.mjs')),str(out/'browser-input.json')],env=env,capture_output=True,timeout=240)
 journey.lib.write(out/'browser.log',cp.stdout+cp.stderr)
 assert cp.returncode == 0, 'real UI flow failed; see private browser-result.json'
 result['passed'] = True; result['browser'] = json.loads((out/'browser-result.json').read_text())
 result['controller_sha256'] = hashlib.sha256(a.controller.read_bytes()).hexdigest()
except Exception:
 print('B09 real UI checks failed; raw diagnostics suppressed.',flush=True)
finally:
 with contextlib.suppress(Exception): run.close()
 patterns = [v.encode() for v in run.passwords if v]
 if (out/'node-setup.input').exists():
  patterns.append(json.loads((out/'node-setup.input').read_text())['enrollment_token'].encode())
 logs = list(out.rglob('*.log')); findings = [str(x.relative_to(out)) for x in logs if any(v in x.read_bytes() for v in patterns)]
 result['secret_log_scan'] = {'files':len(logs),'findings':findings}
 if findings: result['passed'] = False
 (out/'result.json').write_text(json.dumps(result,indent=2)); print('B09 real UI '+('passed' if result['passed'] else 'failed'),flush=True)
raise SystemExit(0 if result['passed'] else 1)
