#!/usr/bin/env python3
"""Assemble immutable reviewed bytes into a separately signed LOCAL RC, no publish."""
import argparse,datetime,hashlib,json,os,shutil,subprocess,tarfile,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
NODE=ROOT/'.local/i04-batch2-release/linux-amd64'
ORIGINAL=ROOT/'.local/b18-release/linux-amd64'
UI=ROOT/'.local/i04b09/hash-fix/artifacts-v2'
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
def encode(o):return (json.dumps(o,ensure_ascii=False,sort_keys=True,indent=2)+'\n').encode()
def check_signature(p,pin):
 assert sha(p/'review-key.pub')==pin
 subprocess.run(['openssl','pkeyutl','-verify','-rawin','-pubin','-inkey',str(p/'review-key.pub'),'-in',str(p/'SHA256SUMS'),'-sigfile',str(p/'SHA256SUMS.sig')],check=True,capture_output=True)
 for line in (p/'SHA256SUMS').read_text().splitlines():
  h,n=line.split('  ');assert '/' not in n and sha(p/n)==h
 m=json.loads((p/'manifest.json').read_text())
 for n,h in m['files'].items():assert sha(p/n)==h
 return m

def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True);p.add_argument('--recovery',type=Path,required=True);p.add_argument('--signing-key',type=Path,required=True);a=p.parse_args()
 out=a.output.resolve();assert not out.exists();assert not out.with_suffix('.tar.gz').exists()
 key=a.signing_key.resolve();assert key.stat().st_mode&0o077==0 and key.parent.stat().st_mode&0o077==0
 rec=a.recovery.resolve();node=check_signature(NODE,'19b1d268fa2017621979f476748e920e37b4ef140fdddfa5d0a13bf612a77189');old=check_signature(ORIGINAL,'2abe9c72c7ac5ff86396615530beb20e6026efa21acbb32e573ac06efd5176b8')
 pub=subprocess.check_output(['openssl','pkey','-in',str(key),'-pubout']);pin=hashlib.sha256(pub).hexdigest();recovery=check_signature(rec,pin)
 assert sha(UI/'meshstrata-controller')=='6c0d9f2a0224e869ac4c5c4b91e8804bfaf58542732267bd8ae76e9537d9f016'
 assert sha(UI/'build-inputs.json')=='d3b9a0d38a1dd10860492dd3233b4e5c16c12f14a59fd634708b6867cb6afbf7'
 inventory=json.loads((UI/'build-inputs.json').read_text())
 for n,h in inventory.items():assert sha(UI/'embed-source'/n)==h,n
 backend=json.loads((UI/'backend-manifest.json').read_text());node_source=json.loads((NODE/'source-files.json').read_text());assert all(node_source.get(n)==h for n,h in backend.items())
 for n,h in json.loads((UI/'frontend-manifest.json').read_text()).items():assert sha(UI/'frontend'/n)==h
 out.parent.mkdir(parents=True,exist_ok=True)
 with tempfile.TemporaryDirectory(prefix='rc-build-',dir=ROOT/'.local/localrc') as tmp:
  stage=Path(tmp)/out.name;stage.mkdir(mode=0o755)
  for source,dest in [(NODE,'roles/node'),(UI,'roles/controller'),(rec,'roles/recovery'),(ORIGINAL,'inputs/original-recovery')]:shutil.copytree(source,stage/dest,symlinks=False)
  for rel,expected in [('.local/i04-batch2-release/meshstrata-node-linux-amd64.tar.gz','5596cf243091f3529772020775c9ab07f4eff099243276a6451fd86ef9ce51f8'),('.local/b18-release/meshstrata-recovery-linux-amd64.tar.gz','4bf1cf5a0f83adf023259c6c78e3ae54650113e6f659cc52a19fb45c0245306a')]:
   source=ROOT/rel;assert sha(source)==expected;shutil.copyfile(source,stage/'inputs'/source.name)
  for rel in ['scripts/release/rc-entry/main.go','scripts/release/rc-entry/rc.sh','scripts/release/rc-entry/controller-local.example.json','scripts/release/package-localrc.py','scripts/release/package-recovery.py','documents/deployment/LOCAL-RC.md']:
   dest=stage/'source'/rel;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(ROOT/rel,dest)
  for name,dest in [('scripts/integration/i04release','prior-release'),('scripts/integration/b18','prior-b18')]:
   folder=stage/'evidence'/dest;folder.mkdir(parents=True)
   for fn in ['evidence.json','RESULT.md' if dest=='prior-release' else 'README.md']:shutil.copyfile(ROOT/name/fn,folder/fn)
  shutil.copyfile(ROOT/'documents/deployment/LOCAL-RC.md',stage/'入口说明.md');shutil.copyfile(ROOT/'scripts/release/rc-entry/controller-local.example.json',stage/'controller-local.example.json');shutil.copyfile(ROOT/'scripts/release/rc-entry/rc.sh',stage/'rc.sh');(stage/'rc.sh').chmod(0o755)
  env=os.environ.copy();env.update(CGO_ENABLED='0',GOMAXPROCS='2',GOOS='linux',GOARCH='amd64',GOTOOLCHAIN='local',GO111MODULE='off',GOPROXY='off',GOSUMDB='off',GOCACHE=str(ROOT/'.local/cache/go'),GOTMPDIR=str(ROOT/'.local/cache/go-tmp'))
  subprocess.run(['go','build','-p','2','-trimpath','-buildvcs=false','-ldflags=-buildid=','-o',str(stage/'meshstrata-rc'),'main.go'],cwd=stage/'source/scripts/release/rc-entry',env=env,check=True)
  assert b'INTERP' not in subprocess.check_output(['readelf','-l',str(stage/'meshstrata-rc')])
  (stage/'review-key.pub').write_bytes(pub)
  # Canonicalize only permissions, never the frozen bytes or inner manifests.
  for path in stage.rglob('*'):
   assert not path.is_symlink()
   path.chmod(0o755 if path.is_dir() or path.name in ['rc.sh','install.sh','meshstrata-rc','meshstrata-controller','meshstrata-agent','meshstrata-installer','meshstrata-recovery','mihomo'] else 0o644)
  files={p.relative_to(stage).as_posix():sha(p) for p in sorted(stage.rglob('*')) if p.is_file()}
  idx=dict(contract='meshstrata.local-rc.v1',status='local_rc',version=out.name.removeprefix('meshstrata-'),created_at=datetime.datetime.now(datetime.timezone.utc).isoformat(),os='linux',architecture='amd64',production_trust=False,roles=dict(controller='roles/controller/meshstrata-controller',agent='roles/node/meshstrata-agent',installer='roles/node/meshstrata-installer',recovery='roles/recovery/meshstrata-recovery'),pins=dict(controller_sha256=sha(UI/'meshstrata-controller'),controller_index_sha256=sha(UI/'frontend/index.html'),node_sha256sums_sha256=sha(NODE/'SHA256SUMS'),node_original_key_sha256=sha(NODE/'review-key.pub'),original_recovery_key_sha256=sha(ORIGINAL/'review-key.pub'),composite_recovery_key_sha256=pin),provenance=dict(controller_original_path=str(UI),controller_build_inputs_sha256=sha(UI/'build-inputs.json'),controller_backend_inputs_match_frozen_node_source=len(backend),controller_version='i04-b09-installer-hash',controller_build_commit=node['base_commit']+'+working-tree.d3b9a0d38a1dd108',controller_build_time='2026-11-30T04:22:24Z',node_manifest=node,original_recovery_manifest=old,composite_recovery_manifest=recovery,composite_recovery_source_base='complete original B18 signed source archive plus only five explicit recovery files; no moving runtime/UI/log-limit input',composite_recovery_changed_inputs=['controller/cmd/recovery/main.go','controller/internal/backup/recovery.go','controller/internal/backup/backup_test.go','documents/deployment/B18-recovery.md','scripts/release/package-recovery.py']),recovery_binding=dict(node_manifest_exact=True,controller_sha256_explicit=True,controller_release_digest_preserved=sha(NODE/'SHA256SUMS'),legacy_b18_will_reject_composite_archive=True),history_erratum='second batch prose 32ebcf93/6ccc0e0b conflicts with BOTH raw result.json 6c0d9f2a/da236a5f; third batch independently measured /proc/PID/exe and HTTPS served bytes; historical files unchanged',files=files)
  (stage/'RC.json').write_bytes(encode(idx));names=[*files,'RC.json'];names.sort();(stage/'SHA256SUMS').write_text(''.join(sha(stage/n)+'  '+n+'\n' for n in names))
  subprocess.run(['openssl','pkeyutl','-sign','-rawin','-inkey',str(key),'-in',str(stage/'SHA256SUMS'),'-out',str(stage/'SHA256SUMS.sig')],check=True,capture_output=True)
  (stage/'SHA256SUMS').chmod(0o644);(stage/'SHA256SUMS.sig').chmod(0o644);stage.rename(out)
 archive=out.with_suffix('.tar.gz')
 with tarfile.open(archive,'w:gz') as t:t.add(out,arcname=out.name)
 print(json.dumps(dict(directory=str(out),archive=str(archive),archive_bytes=archive.stat().st_size,archive_sha256=sha(archive),rc_public_key_file_sha256=pin,bootstrap_sha256=sha(out/'rc.sh'),verifier_sha256=sha(out/'meshstrata-rc'),rc_index_sha256=sha(out/'RC.json'),composite_recovery_sha256=sha(out/'roles/recovery/meshstrata-recovery')),indent=2))
if __name__=='__main__':main()
