#!/usr/bin/env python3
"""Check only this task's candidate overlay; never enumerate protected evidence."""
import hashlib,json,re,subprocess,sys
from pathlib import Path
root=Path(__file__).resolve().parents[3];candidate=Path(sys.argv[1]).resolve();assert candidate.is_relative_to(root/'.local/i04b11')
manifest=json.loads((candidate/'candidate.json').read_text());findings=[]
for rel,digest in manifest['overlay'].items():
 data=(root/rel).read_bytes()
 if hashlib.sha256(data).hexdigest()!=digest:findings.append(rel+': differs from checked overlay')
 raw=data.decode()
 if re.search(r'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----|(?:password|token|secret)\s*[:=]\s*[\'"][A-Za-z0-9_\-]{32,}[\'"]|/subscriptions/v1/(?:config|provider)/[A-Za-z0-9_-]{43}',raw):findings.append(rel+': possible embedded credential/capability')
 if '/Live' in rel or '/data/b11/' in rel:
  if re.search(r'localStorage|sessionStorage|console\.|\bfetch\s*\(|demo/workspace|demo/seeds|useSimulatedTask',raw):findings.append(rel+': live boundary violation')
changed=subprocess.run(['git','diff','--check','--',*manifest['overlay']],cwd=root,capture_output=True,text=True)
if changed.returncode:findings.append('git diff --check failed')
print(json.dumps({'checkedFiles':len(manifest['overlay']),'exactOverlayMatches':not any('differs' in f for f in findings),'secretAndBoundaryFindings':findings,'gitDiffCheckExitCode':changed.returncode},indent=2));sys.exit(bool(findings))
