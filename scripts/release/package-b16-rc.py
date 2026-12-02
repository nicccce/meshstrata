#!/usr/bin/env python3
"""Build a new immutable B16 LOCAL RC from RC4 signed inputs + B16 pinned allowlist.
No worktree-wide copy, downloads, host install, old release replacement or publishing.
"""
import argparse,datetime,hashlib,json,os,shutil,subprocess,tarfile,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];BASE=ROOT/'.local/b16rc';OLD=ROOT/'.local/localrc-delivery/meshstrata-local-rc4';MODULE='github.com/nicccce/meshstrata'
NODE_FILES=['install.sh','meshstrata-installer','meshstrata-agent','meshstrata-controller','mihomo','meshstrata-node.service','meshstrata-node.openrc','manifest.json','source-files.json','source.tar.gz','README.md']
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
def enc(v):return (json.dumps(v,ensure_ascii=False,sort_keys=True,indent=2)+'\n').encode()
def call(args,**kw):return subprocess.check_output(list(map(str,args)),**kw)
def extract_source(package,dest):
 inv=json.loads((package/'source-files.json').read_text())
 with tarfile.open(package/'source.tar.gz') as t:
  members=t.getmembers();assert len(members)==len(inv)
  for m in members:
   assert m.isfile() and m.name in inv and not m.name.startswith('/') and '..' not in Path(m.name).parts
   b=t.extractfile(m).read();assert hashlib.sha256(b).hexdigest()==inv[m.name];p=dest/m.name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b)
def sign(folder,names,key):
 (folder/'SHA256SUMS').write_text(''.join(sha(folder/n)+'  '+n+'\n' for n in names))
 call(['openssl','pkeyutl','-sign','-rawin','-inkey',key,'-in',folder/'SHA256SUMS','-out',folder/'SHA256SUMS.sig']);(folder/'review-key.pub').write_bytes(call(['openssl','pkey','-in',key,'-pubout']))
def main():
 p=argparse.ArgumentParser();p.add_argument('--output',type=Path,required=True);p.add_argument('--signing-key',type=Path,required=True);a=p.parse_args();out=a.output.resolve();key=a.signing_key.resolve();assert not out.exists() and not out.with_suffix('.tar.gz').exists();assert key.stat().st_mode&0o077==0 and key.parent.stat().st_mode&0o077==0
 assert sha(OLD.with_suffix('.tar.gz'))=='d7c93de8ee4231bf7a61e903c570ac861a35280f2fd0d60402d58f956211e597'
 assert sha(OLD/'review-key.pub')=='f7da1267d018ab00eb634d602c094e7b8ca5c04f3a757f53f98996422efafc5b'
 call(['openssl','pkeyutl','-verify','-rawin','-pubin','-inkey',OLD/'review-key.pub','-in',OLD/'SHA256SUMS','-sigfile',OLD/'SHA256SUMS.sig'])
 oldidx=json.loads((OLD/'RC.json').read_text());assert all(sha(OLD/n)==h for n,h in oldidx['files'].items())
 b16=json.loads((ROOT/'documents/backend-delivery/I04-B16-evidence.json').read_text());deltas={n:h for n,h in b16['scope_files_sha256'].items() if n.split('/')[0] in ['agent','controller','internal','installer']};assert all(sha(ROOT/n)==h for n,h in deltas.items())
 source=BASE/'frozen-source';assert not source.exists();source.mkdir(mode=0o700)
 extract_source(OLD/'roles/node',source);extract_source(OLD/'roles/recovery',source)
 dist=source/'controller/internal/webui/dist';shutil.rmtree(dist);shutil.copytree(OLD/'roles/controller/frontend',dist)
 for n in [*deltas,'documents/deployment/B16-logging.md','documents/deployment/B16-RC.md','scripts/release/package-b16-rc.py','controller/internal/backup/recovery.go']:
  dest=source/n;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(ROOT/n,dest)
 # Build only the exact role graph and its affected tests/templates/docs.
 env=os.environ.copy();env.update(CGO_ENABLED='0',GOMAXPROCS='1',GOOS='linux',GOARCH='amd64',GOTOOLCHAIN='local',GOPROXY='off',GOSUMDB='off',GOCACHE=str(ROOT/'.local/cache/go'),GOTMPDIR=str(ROOT/'.local/cache/go-tmp'))
 names={'go.mod','go.sum','scripts/compat/mihomo/version-lock.json','scripts/release/package-b16-rc.py','documents/deployment/B16-RC.md','documents/deployment/B16-logging.md','documents/deployment/B18-recovery.md','installer/install.sh','installer/README.md','installer/templates/meshstrata-node.service','installer/templates/meshstrata-node.openrc','controller/internal/backup/backup_test.go',*deltas}
 raw=call(['go','list','-mod=readonly','-deps','-json','./controller/cmd','./agent/cmd','./installer/cmd','./controller/cmd/recovery'],cwd=source,env=env).decode();decoder=json.JSONDecoder()
 while raw.strip():
  obj,end=decoder.raw_decode(raw.lstrip());raw=raw.lstrip()[end:]
  if obj.get('Module',{}).get('Path')!=MODULE:continue
  directory=Path(obj['Dir']);assert directory.is_relative_to(source)
  for n in obj.get('GoFiles',[])+obj.get('EmbedFiles',[])+obj.get('SFiles',[]):names.add((directory/n).relative_to(source).as_posix())
 # Drop unused inherited source, retaining only the immutable rebuild inventory.
 for f in list(source.rglob('*')):
  if f.is_file() and f.relative_to(source).as_posix() not in names:f.unlink()
 inventory={n:sha(source/n) for n in sorted(names)};rawinv=enc(inventory);digest=hashlib.sha256(rawinv).hexdigest();base=b16['base_head'];commit=base+'+working-tree.'+digest[:16];version='i04-b16-local-rc1';now=datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ');flags=' '.join('-X '+MODULE+'/internal/buildinfo.'+k+'='+v for k,v in [('Version',version),('Commit',commit),('BuildTime',now)])
 (BASE/'source-files.json').write_bytes(rawinv);(BASE/'source-provenance.json').write_bytes(enc(dict(base_rc4_archive_sha256=sha(OLD.with_suffix('.tar.gz')),b16_pinned_deltas=deltas,own_recovery_delta={'controller/internal/backup/recovery.go':inventory['controller/internal/backup/recovery.go']},ui_manifest_sha256=sha(OLD/'roles/controller/frontend-manifest.json'),base_commit=base,build_commit=commit,source_digest=digest,go_version=call(['go','version'],env=env).decode().strip(),build_time=now,version=version,env='CGO0 linux/amd64 mod=readonly trimpath buildvcs=false; project locks/cache; no network')))
 stage=BASE/'package-stage';assert not stage.exists();node=stage/'roles/node';rec=stage/'roles/recovery';node.mkdir(parents=True);rec.mkdir()
 for component,target,dest in [('controller','controller/cmd',node),('agent','agent/cmd',node),('installer','installer/cmd',node),('recovery','controller/cmd/recovery',rec)]:
  subprocess.run(['go','build','-mod=readonly','-p','1','-trimpath','-buildvcs=false','-ldflags',flags,'-o',str(dest/('meshstrata-'+component)),'./'+target],cwd=source,env=env,check=True)
 for n,dest in [('installer/install.sh','install.sh'),('installer/README.md','README.md'),('installer/templates/meshstrata-node.service','meshstrata-node.service'),('installer/templates/meshstrata-node.openrc','meshstrata-node.openrc')]:shutil.copyfile(source/n,node/dest)
 shutil.copyfile(OLD/'roles/node/mihomo',node/'mihomo');assert sha(node/'mihomo')=='19cbe7ba1523a92ed2d0a30716ea093de57db05b7844db23de2b9c21fd7a1afa'
 for folder in [node,rec]:
  (folder/'source-files.json').write_bytes(rawinv)
  with tarfile.open(folder/'source.tar.gz','w:gz') as t:
   for n in sorted(names):t.add(source/n,arcname=n,recursive=False)
 common=dict(os='linux',architecture='amd64',base_commit=base,build_commit=commit,dirty=True,source_digest=digest,build_time=now,go_version=call(['go','version'],env=env).decode().strip(),version=version,trust='new independently approved local B16 RC review key; not production trust')
 m=dict(common,contract='meshstrata.node-package.v1',mihomo_version='v1.19.33',mihomo_sha256=sha(node/'mihomo'),files={n:sha(node/n) for n in NODE_FILES if n!='manifest.json'});(node/'manifest.json').write_bytes(enc(m));sign(node,NODE_FILES,key)
 shutil.copyfile(source/'documents/deployment/B16-RC.md',rec/'recovery.md');rnames=['meshstrata-recovery','recovery.md','source-files.json','source.tar.gz'];rm=dict(common,contract='meshstrata.recovery-tool.v1',cgo_enabled=False,source_files=len(names),supported_database_schema=12,backup_contract='meshstrata.recovery.v1',encryption='AES-256-GCM; separate 32-byte recovery key',tested_input_release_sha256=sha(node/'SHA256SUMS'),files={n:sha(rec/n) for n in rnames});(rec/'manifest.json').write_bytes(enc(rm));sign(rec,rnames+['manifest.json'],key)
 # Freeze the existing reviewed bootstrap/dispatcher, replacing only exact role
 # pins/layout and omitting unrelated old packages. The old RC4 remains separate.
 entry=(OLD/'source/scripts/release/rc-entry/main.go').read_text();entry=entry.replace('19b1d268fa2017621979f476748e920e37b4ef140fdddfa5d0a13bf612a77189',sha(node/'review-key.pub')).replace('4e67a96dcff1982981bc3a56052bc87b0b6695e4587fc569a5a3ebcd34dd6918',sha(node/'SHA256SUMS')).replace('6c0d9f2a0224e869ac4c5c4b91e8804bfaf58542732267bd8ae76e9537d9f016',sha(node/'meshstrata-controller')).replace('{"inputs/original-recovery", originalRecoveryKey, "meshstrata.recovery-tool.v1"}, ','').replace('roles/controller/meshstrata-controller','roles/node/meshstrata-controller').replace('roles/controller/frontend','ui/frontend')
 code=stage/'source/rc';code.mkdir(parents=True);(code/'main.go').write_text(entry);shutil.copyfile(OLD/'rc.sh',stage/'rc.sh');shutil.copyfile(ROOT/'scripts/release/package-b16-rc.py',stage/'source/package-b16-rc.py');shutil.copyfile(BASE/'source-provenance.json',stage/'source/provenance.json')
 subenv=dict(env,GO111MODULE='off');subprocess.run(['go','build','-p','1','-trimpath','-buildvcs=false','-ldflags=-buildid=','-o',str(stage/'meshstrata-rc'),'main.go'],cwd=code,env=subenv,check=True)
 ui=stage/'ui';ui.mkdir();shutil.copytree(OLD/'roles/controller/frontend',ui/'frontend');shutil.copyfile(OLD/'roles/controller/frontend-manifest.json',ui/'frontend-manifest.json')
 for src,dest in [(source/'documents/deployment/B16-RC.md','入口说明.md'),(source/'documents/deployment/B16-logging.md','B16-logging.md'),(OLD/'controller-local.example.json','controller-local.example.json')]:shutil.copyfile(src,stage/dest)
 (stage/'review-key.pub').write_bytes((node/'review-key.pub').read_bytes())
 for f in stage.rglob('*'):f.chmod(0o755 if f.is_dir() or f.name in ['meshstrata-rc','rc.sh','install.sh','meshstrata-installer','meshstrata-agent','meshstrata-controller','meshstrata-recovery','mihomo'] else 0o644)
 files={p.relative_to(stage).as_posix():sha(p) for p in sorted(stage.rglob('*')) if p.is_file()};idx=dict(contract='meshstrata.local-rc.v1',status='local_rc',version=version,created_at=now,os='linux',architecture='amd64',production_trust=False,roles=dict(controller='roles/node/meshstrata-controller',agent='roles/node/meshstrata-agent',installer='roles/node/meshstrata-installer',recovery='roles/recovery/meshstrata-recovery'),pins=dict(controller_sha256=sha(node/'meshstrata-controller'),node_sha256sums_sha256=sha(node/'SHA256SUMS'),composite_recovery_key_sha256=sha(rec/'review-key.pub')),provenance=json.loads((BASE/'source-provenance.json').read_text()),old_rc4=dict(archive_sha256=sha(OLD.with_suffix('.tar.gz')),restore_with='original independently approved RC4 only; no upgrade/rebinding'),files=files);(stage/'RC.json').write_bytes(enc(idx));sign(stage,sorted([*files,'RC.json']),key)
 out.parent.mkdir(parents=True,exist_ok=True);stage.rename(out)
 archive=out.with_suffix('.tar.gz')
 with tarfile.open(archive,'w:gz',compresslevel=3) as t:t.add(out,arcname=out.name)
 pins=dict(status='candidate_ready_for_independent_acceptance',directory=str(out),archive=str(archive),archive_bytes=archive.stat().st_size,archive_sha256=sha(archive),manifest=str(out/'RC.json'),manifest_sha256=sha(out/'RC.json'),sha256sums_sha256=sha(out/'SHA256SUMS'),public_key=str(out/'review-key.pub'),public_key_sha256=sha(out/'review-key.pub'),bootstrap_sha256=sha(out/'rc.sh'),verifier_sha256=sha(out/'meshstrata-rc'),roles={n:dict(path=str(out/path),sha256=sha(out/path)) for n,path in idx['roles'].items()},templates={n:sha(out/'roles/node'/n) for n in ['meshstrata-node.service','meshstrata-node.openrc']},node_package_sha256sums_sha256=sha(out/'roles/node/SHA256SUMS'),recovery_manifest_sha256=sha(out/'roles/recovery/manifest.json'),ui_manifest_sha256=sha(out/'ui/frontend-manifest.json'),ui_index_sha256=sha(out/'ui/frontend/index.html'),build_commit=commit,source_digest=digest,production_trust=False,no_inplace_upgrade=True,assembly_recovery_smoke='pending',platform_acceptance='separate session; pending')
 prefix=['sh',str(out/'rc.sh'),'--trust-key',str(out/'review-key.pub'),'--trust-key-sha256',pins['public_key_sha256'],'--verifier-sha256',pins['verifier_sha256']];pins['commands']={'verify':prefix+['verify'],'installer_verify_only':prefix+['installer','--verify-only'],'controller':prefix+['controller','run','-config','/private/controller.json'],'new_backup':prefix+['recovery','backup','-config','/private/controller.json','-key-file','/separate-keys/recovery.key','-output','/private-backups/controller.msb','-ack-services-stopped'],'new_restore':prefix+['recovery','restore','-input','/private-backups/controller.msb','-key-file','/separate-keys/recovery.key','-target','/private/new-controller','-ack-snapshot-boundary'],'node_install_public':prefix+['installer','--controller','https://CONTROL_HOST:PORT','--ca-file','/media/trusted/control-ca.pem','--ca-fingerprint','APPROVED_CA_DER_SHA256','--api-endpoint','API_IP:PORT','--protect-endpoint','MESH_IP:PORT','--input-stdin']};pins['node_install_stdin']='page-generated meshstrata.setup.v1 input incl existing plan/enrollment_token; 0700/0600 local file or restricted pipe; never argv/env; explicit APPROVE';pins['raw_bootstrap_independent_pins']={'key_file_sha256':pins['public_key_sha256'],'installer_sha256':pins['roles']['installer']['sha256']};pins['old_rc4_directory']=str(OLD)
 handoff=ROOT/'.local/b16-rc-handoff.json';assert not handoff.exists();handoff.write_bytes(enc(pins));(out.parent/'REVIEW-PINS.json').write_bytes(enc(pins));print(json.dumps(pins,indent=2))
if __name__=='__main__':main()
