#!/usr/bin/env python3
"""Targeted independent rebuild/checks from the signed candidate source only."""
import hashlib,json,os,subprocess,tarfile,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];BASE=ROOT/'.local/b16rc';sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
def main():
 h=json.loads((ROOT/'.local/b16-rc-handoff.json').read_text());rc=Path(h['directory']);node=rc/'roles/node';m=json.loads((node/'manifest.json').read_text());checks=[]
 for name in ['verify','installer_verify_only']:
  subprocess.run(h['commands'][name],check=True,capture_output=True,timeout=60);checks.append(name)
 for n in ['meshstrata-node.service','meshstrata-node.openrc']:assert sha(node/n)==h['templates'][n]
 raw=['sh',str(node/'install.sh'),'--trust-key',h['public_key'],'--trust-key-sha256',h['public_key_sha256'],'--installer-sha256',h['roles']['installer']['sha256'],'--verify-only']
 subprocess.run(raw,check=True,capture_output=True,timeout=60);checks.append('raw_page_command_structure_new_key_and_installer_hash_accepted')
 old=raw.copy();old[old.index('--installer-sha256')+1]='303ebb4fe1fb38d236d0540c9f9da8bf2bf0a9515cbb6cc7e109beb741be3a3d';r=subprocess.run(old,capture_output=True,timeout=60);assert r.returncode!=0;checks.append('old_installer_fingerprint_refused_with_new_signed_package')
 assert sha(node/'mihomo')=='19cbe7ba1523a92ed2d0a30716ea093de57db05b7844db23de2b9c21fd7a1afa';checks.append('locked_mihomo_exact_original_bytes')
 with tempfile.TemporaryDirectory(prefix='repro-',dir=BASE) as tmp:
  root=Path(tmp);source=root/'source';source.mkdir();inv=json.loads((node/'source-files.json').read_text())
  with tarfile.open(node/'source.tar.gz') as t:
   members=t.getmembers();assert len(members)==len(inv)
   for x in members:
    assert x.isfile() and x.name in inv and '..' not in Path(x.name).parts and not x.name.startswith('/');b=t.extractfile(x).read();assert hashlib.sha256(b).hexdigest()==inv[x.name];p=source/x.name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b)
  env=os.environ.copy();env.update(CGO_ENABLED='0',GOMAXPROCS='1',GOOS='linux',GOARCH='amd64',GOTOOLCHAIN='local',GOPROXY='off',GOSUMDB='off',GOCACHE=str(ROOT/'.local/cache/go'),GOTMPDIR=str(ROOT/'.local/cache/go-tmp'))
  flags=' '.join('-X github.com/nicccce/meshstrata/internal/buildinfo.'+k+'='+v for k,v in [('Version',m['version']),('Commit',m['build_commit']),('BuildTime',m['build_time'])])
  for role,target in [('controller','controller/cmd'),('agent','agent/cmd'),('installer','installer/cmd'),('recovery','controller/cmd/recovery')]:
   path=root/role;subprocess.run(['go','build','-mod=readonly','-p','1','-trimpath','-buildvcs=false','-ldflags',flags,'-o',str(path),'./'+target],cwd=source,env=env,check=True);assert sha(path)==h['roles'][role]['sha256'];assert b'INTERP' not in subprocess.check_output(['readelf','-l',str(path)]);checks.append(role+'_byte_identical_static_rebuild_from_signed_frozen_source')
  r=subprocess.run(['go','test','-mod=readonly','-p','1','./internal/logging','./internal/config','./internal/command','./controller/internal/backup'],cwd=source,env=env,capture_output=True,timeout=150);(BASE/'targeted-tests.log').write_bytes(r.stdout+r.stderr);assert r.returncode==0;checks.append('only_changed_logging_config_command_and_backup_tests')
  helper=root/'meshstrata-rc';env['GO111MODULE']='off';subprocess.run(['go','build','-p','1','-trimpath','-buildvcs=false','-ldflags=-buildid=','-o',str(helper),'main.go'],cwd=rc/'source/rc',env=env,check=True);assert sha(helper)==h['verifier_sha256'];checks.append('outer_verifier_byte_identical_frozen_source_rebuild')
 result=dict(result='pass',checks=checks,artifact_archive_sha256=h['archive_sha256'],source_digest=h['source_digest']);(BASE/'reproduce-result.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result))
if __name__=='__main__':main()
