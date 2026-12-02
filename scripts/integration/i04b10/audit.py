#!/usr/bin/env python3
"""Exact B10 deliverable hashes and a content-suppressed secret scan."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
ROOT = Path('/root/meshstrata')
BASE = '08a79bc87154c67a28fee83468ed5e201fef5a18'
ALLOWED = ['controller/web/src/features/routes','controller/web/src/features/route-editor','controller/web/src/features/egress','controller/web/src/data/b10','scripts/integration/i04b10','documents/backend-delivery/I04-B10.md','documents/backend-delivery/I04-B10-evidence.json']
changed = subprocess.check_output(['git','diff','--name-only',BASE,'--',*ALLOWED],cwd=ROOT,text=True).splitlines()
added = subprocess.check_output(['git','ls-files','--others','--exclude-standard','--',*ALLOWED],cwd=ROOT,text=True).splitlines()
paths = sorted(set(p for p in changed+added if '__pycache__' not in Path(p).parts))
hashes = {p:hashlib.sha256((ROOT/p).read_bytes()).hexdigest() for p in paths}
patterns = {'private_pem':r'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----','capability_url':r'/subscriptions/v1/config/[A-Za-z0-9_-]{43}','literal_password':r'''["']password["']\s*:\s*["'][^"']{8,}["']'''}
findings = []; reviewed = []
for p in paths:
 for rule,pattern in patterns.items():
  matches = re.findall(pattern,(ROOT/p).read_text())
  if not matches: continue
  item = {'path':p,'rule':rule}
  if rule == 'literal_password' and p == 'controller/web/src/features/routes/locales/en.ts' and all(m.partition(':')[2].strip() == json.dumps('Proxy password') for m in matches):
   reviewed.append({**item,'classification':'exact UI translation label, not a credential'})
  else: findings.append(item)
result = {'base':BASE,'files':hashes,'secret_scan':{'rules':list(patterns),'findings':findings,'reviewed_false_positives':reviewed},'diff_check_exit':subprocess.run(['git','diff','--check','--',*ALLOWED],cwd=ROOT).returncode}
out = Path(sys.argv[1]); out.write_text(json.dumps(result,indent=2,ensure_ascii=False)+'\n')
print(f'B10 audit: {len(hashes)} files; secret findings={len(findings)}; diff check={result["diff_check_exit"]}')
sys.exit(bool(findings or result['diff_check_exit']))
