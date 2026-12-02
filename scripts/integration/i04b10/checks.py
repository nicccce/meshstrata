#!/usr/bin/env python3
"""Serialize the final B10-only candidate's checks; check-pages owns its lock."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time
ROOT = Path('/root/meshstrata')
candidate = Path(sys.argv[1]).resolve()
evidence = ROOT/'.local/i04b10'/sys.argv[2]
evidence.mkdir(mode=0o700)
assert candidate.parent == ROOT/'.local/i04b10'
local = candidate/'.local'; local.mkdir(exist_ok=True)
lock = local/'frontend-check.lock'
if not lock.exists(): lock.symlink_to(ROOT/'.local/frontend-check.lock')
env = dict(os.environ,NODE_OPTIONS='--max-old-space-size=1024',B10_RUNTIME=str(ROOT/'.local/i04b10'))
checks = [
 ('pages',['bash',str(candidate/'controller/web/scripts/check-pages.sh')]),
 ('private',['flock',str(ROOT/'.local/frontend-check.lock'),'node',str(candidate/'scripts/integration/i04b10/check.mjs'),str(candidate)]),
 ('vue-ssr',['flock',str(ROOT/'.local/frontend-check.lock'),'node',str(candidate/'scripts/integration/i04b10/ui.mjs'),str(candidate)]),
]
results = []
for name,command in checks:
 start=time.monotonic()
 with (evidence/(name+'.log')).open('wb') as output:
  result=subprocess.run(command,cwd=ROOT,env=env,stdout=output,stderr=output)
 results.append({'name':name,'command':command,'exit_code':result.returncode,'seconds':round(time.monotonic()-start,3),'node_options':env['NODE_OPTIONS']})
 (evidence/'checks.json').write_text(json.dumps(results,indent=2)+'\n')
 print(name, 'exit='+str(result.returncode),flush=True)
 if result.returncode: sys.exit(1)
