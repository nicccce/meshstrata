#!/usr/bin/env python3
"""Prepare fixed B16 role trust now; execute addon only after final handoff."""
import hashlib,json,os,subprocess,sys
from pathlib import Path
sys.dont_write_bytecode=True
from environment import ROOT,owned
from support import sha
run=owned(Path(sys.argv[1]));h=json.loads((ROOT/'.local/b17-controller-service-handoff.json').read_text());fixed=h['fixed_product'];old=json.loads((ROOT/'.local/b16-rc-handoff.json').read_text());rc=Path(fixed['directory'])
assert fixed['archive_sha256']==old['archive_sha256']and fixed['key_file_sha256']==old['public_key_sha256']
assert sha(rc/'roles/node/SHA256SUMS')==fixed['node_sha256sums_sha256'];assert sha(old['roles']['controller']['path'])==fixed['controller_sha256']
assert sha(old['public_key'])==fixed['key_file_sha256']and sha(rc/'meshstrata-rc')==old['verifier_sha256']
p=subprocess.run(old['commands']['verify'],capture_output=True,timeout=90,env=dict(os.environ,GOMAXPROCS='2'));assert p.returncode==0;v=json.loads(p.stdout);assert v['status']=='local_rc_verified'
(run/'fixed-product-preflight.json').write_text(json.dumps(dict(result='pass',fixed_product=fixed,verified=v,roles=old['roles'],addon_not_yet_executable=h['addon_sha256']is None),indent=2)+'\n');print('fixed B16 role bytes/signatures verified; addon readiness checked separately')
