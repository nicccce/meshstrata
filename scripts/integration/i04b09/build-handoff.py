#!/usr/bin/env python3
"""Freeze the checked frontend, build HTTPS Controller offline, announce artifacts.
Run after check-pages.sh, under the same frontend check lock.
"""
import datetime
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
ROOT=Path(__file__).resolve().parents[3]
log=(ROOT/'.local/i04b09/hash-fix/combined-build-v2.log').read_text()
assert all(value in log for value in ('Foundation checks passed','i18n checks passed','B09 data checks passed','Live dependency boundary passed','✓ built in ')), 'combined frontend check did not finish successfully'
out=ROOT/'.local/i04b09/hash-fix/artifacts-v2';out.mkdir(parents=True,exist_ok=False)
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
encode=lambda v:json.dumps(v,sort_keys=True,separators=(',',':')).encode()
backend={}
for n in ('go.mod','go.sum'):backend[n]=sha(ROOT/n)
for folder in ('controller/cmd','controller/internal','internal'):
 for p in sorted((ROOT/folder).rglob('*')):
  if p.is_file() and (p.suffix=='.go' and not p.name.endswith('_test.go') or p.suffix=='.sql'):backend[str(p.relative_to(ROOT))]=sha(p)
backend_digest=hashlib.sha256(encode(backend)).hexdigest()
previous=json.loads((ROOT/'.local/i04b09/hash-fix/initial-handoff.json').read_text())
assert backend_digest==previous['backend_source_sha256'], 'unexpected backend source change from handed-off candidate'
stage=out/'embed-source';stage.mkdir()
for n in backend:
 dest=stage/n;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(ROOT/n,dest)
# Preserve any non-Go embedded inputs used by production packages.
for folder in ('controller/cmd','controller/internal','internal'):
 for p in (ROOT/folder).rglob('*'):
  if p.is_file() and 'webui/dist' not in str(p.relative_to(ROOT)) and p.suffix in ('.json','.yaml','.yml','.html'):
   dest=stage/p.relative_to(ROOT);dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(p,dest)
dist=out/'frontend';shutil.copytree(ROOT/'controller/internal/webui/dist',dist)
shutil.copytree(dist,stage/'controller/internal/webui/dist',dirs_exist_ok=True)
manifest={str(p.relative_to(dist)):sha(p) for p in sorted(dist.rglob('*')) if p.is_file()}
manifest_file=out/'frontend-manifest.json';manifest_file.write_text(json.dumps(manifest,indent=2)+'\n')
(out/'backend-manifest.json').write_text(json.dumps(backend,indent=2)+'\n')
fingerprint={str(p.relative_to(stage)):sha(p) for p in sorted(stage.rglob('*')) if p.is_file()}
fingerprint_file=out/'build-inputs.json';fingerprint_file.write_bytes(encode(fingerprint))
assert all(sha(ROOT/n)==value for n,value in backend.items()),'backend changed during snapshot'
commit=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip();stamp=datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
fingerprint_digest=sha(fingerprint_file);binary=out/'meshstrata-controller';pkg='github.com/nicccce/meshstrata/internal/buildinfo'
flags=f'-X {pkg}.Version=i04-b09-installer-hash -X {pkg}.Commit={commit}+working-tree.{fingerprint_digest[:16]} -X {pkg}.BuildTime={stamp}'
env=dict(os.environ,CGO_ENABLED='0',GOMAXPROCS='2',GOPROXY='off',GOSUMDB='off',GOCACHE=str(ROOT/'.local/cache/go'),GOTMPDIR=str(ROOT/'.local/cache/go-tmp'))
subprocess.run(['go','build','-mod=readonly','-p','2','-trimpath','-ldflags',flags,'-o',str(binary),'./controller/cmd'],cwd=stage,env=env,check=True)
archive=Path(shutil.make_archive(str(out/'frontend'),'gztar',root_dir=dist))
release=ROOT/'.local/i04-batch2-release/linux-amd64';approved=json.loads((ROOT/'.local/i04b09/hash-fix/approved-trust.json').read_text())
marker={'ready_for_independent_acceptance':True,'supersedes_controller_sha256':'32ebcf93b89f61c06c341492480fdeb81086d2e522469b25a1ed8329f28274a0','supersedes_index_html_sha256':'6ccc0e0b659a55ae837a9b36b6593f4a4bdbc36408ab9c5626fa9b87752157b4','difference_from_previous_candidate':'Frontend-only correction: temporarily invalid setup choices now yield undefined inside the computed getter, avoiding a reactive rendering exception while editing port pools. Installer hash field, command flags and platform gates are unchanged. Previous failed browser and successful bootstrap evidence preserved under hash-fix/*-initial-candidate. Backend/installer sources unchanged.','created_at':stamp,'timezone':'UTC','controller_binary':str(binary),'controller_sha256':sha(binary),'controller_supports':'Existing production run -config <private HTTPS Controller config>; ordinary initialize-admin and session flows retained. No prestarted test server or secrets in this handoff.','frontend_dist':str(dist),'index_html':str(dist/'index.html'),'index_html_sha256':sha(dist/'index.html'),'frontend_manifest':str(manifest_file),'frontend_manifest_sha256':sha(manifest_file),'frontend_archive':str(archive),'frontend_archive_sha256':sha(archive),'backend_source_sha256':backend_digest,'build_fingerprint':str(fingerprint_file),'build_fingerprint_sha256':fingerprint_digest,'base_commit':commit,'build':'Offline -mod=readonly Go build from frozen production Go/SQL and checked embedded UI; full working-tree fingerprint above.','frozen_installer_package':str(release),'frozen_installer_sha256':approved['installer_sha256'],'frozen_bootstrap_sha256':approved['bootstrap_sha256'],'frozen_signer_key_sha256':approved['signer_key_sha256'],'trust_scope':'These package fingerprints identify the explicitly frozen local-review artifact. Operator approval must arrive through an independent offline channel; production UI never reads package/manifest to fill them.','ui_steps':['Sign in normally, Nodes sidebar -> Add Node or select node.','Choose target service platform before approving settings. Alpine/OpenRC: pool_first >=1024; Ubuntu keeps approved low ports.','Fill and approve public setup choices, generate the current-revision plan.','Enter three independently approved values in separate fields: signer public-key file SHA256, installer binary SHA256, Controller CA certificate DER SHA256. Fill trusted file paths and protected API/mesh endpoints.','Approve trust and private transfer, Copy installation command; it includes --installer-sha256. Download the action-scoped private input, transfer to 0700 directory/0600 file and feed stdin from the verified offline package directory.','After real installation/report, Refresh -> review full plan/report Pins -> Apply -> Observe current ready -> open existing route editor; stale requires reapproval.'],'checks_log':str(ROOT/'.local/i04b09/hash-fix/combined-build-v2.log'),'targeted_browser_result':str(ROOT/'.local/i04b09/hash-fix/browser/result.json'),'targeted_bootstrap_result':str(ROOT/'.local/i04b09/hash-fix/bootstrap/result.json'),'acceptance_boundary':'This artifact is immediately usable by the independent HTTPS/UI acceptance runner. Targeted regressions do not replace full two-node/platform/forwarding journey acceptance.','global_journeys_unchanged':True,'pushed':False}
path=ROOT/'.local/i04-batch2-ui-handoff.json';tmp=path.with_suffix('.json.tmp');tmp.write_text(json.dumps(marker,ensure_ascii=False,indent=2)+'\n');tmp.replace(path)
print('Independent acceptance handoff ready: '+str(path),flush=True)
