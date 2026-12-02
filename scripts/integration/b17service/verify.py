#!/usr/bin/env python3
import json,os,subprocess,sys
from pathlib import Path
sys.dont_write_bytecode=True
from environment import ROOT,owned
from support import sha
run=owned(Path(sys.argv[1]));out=run/'candidate-accepted.json';assert not out.exists()
hp=ROOT/'.local/b17-controller-service-handoff.json';rp=ROOT/'.local/b17-release/REVIEW-PINS.json';assert hp.read_bytes()==rp.read_bytes();h=json.loads(hp.read_text());assert h['status']=='candidate_ready_for_independent_platform_acceptance'
assert h['addon_sha256']=='4f9179499b4180b58c2e01a6619efaeb212488da7af546ce4a6c7bb35264afe1'
a=Path(h['addon_directory']);f=h['fixed_product'];rc=Path(f['directory'])
for p,key in [(Path(h['addon_archive']),'addon_sha256'),(a/'manifest.json','addon_manifest_sha256'),(a/'review-key.pub','addon_public_key_sha256'),(a/'SHA256SUMS','addon_sha256sums_sha256'),(a/'controller-service.sh','bootstrap_sha256'),(a/'meshstrata-service','service_tool_sha256')]:assert sha(p)==h[key]
for n,d in h['templates'].items():assert sha(a/n)==d
assert sha(rc/'roles/node/SHA256SUMS')==f['node_sha256sums_sha256'];assert sha(rc/'review-key.pub')==f['key_file_sha256'];assert sha(rc/'roles/node/meshstrata-controller')==f['controller_sha256']
p=subprocess.run(h['commands']['verify'],capture_output=True,timeout=90,env=dict(os.environ,GOMAXPROCS='2'));assert p.returncode==0,'signed addon verifier refused';h['verification_receipt']=json.loads(p.stdout);h['handoff_sha256']=sha(hp)
free=os.statvfs(ROOT).f_bavail*os.statvfs(ROOT).f_frsize;ctl=(rc/'roles/node/meshstrata-controller').stat().st_size;node=sum((rc/'roles/node'/n).stat().st_size for n in ('meshstrata-agent','meshstrata-controller','mihomo'))
h['space_recheck']=dict(available=free,controller_copy=ctl,node_copies=node,anticipated_both_total=2*(ctl+node),projected_free_after_both=free-2*(ctl+node),reserve=128<<20)
out.write_text(json.dumps(h,indent=2)+'\n');print('exact addon archive, independent pins, templates and frozen B16 role signatures verified; free MiB',round(free/2**20,1),'projected both free MiB',round((free-2*(ctl+node))/2**20,1))
