#!/usr/bin/env python3
"""Small signed B17 addon; exact B16 product reused, no role binary rebuild."""
import datetime,hashlib,json,os,shutil,subprocess,tarfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];BASE=ROOT/'.local/b17';PRODUCT=ROOT/'.local/b16rc-delivery/meshstrata-b16-local-rc1';FROZEN=ROOT/'.local/b16rc/frozen-source';MODULE='github.com/nicccce/meshstrata'
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
def encode(v):return (json.dumps(v,sort_keys=True,ensure_ascii=False,indent=2)+'\n').encode()
def main():
 out=ROOT/'.local/b17-release/controller-service-v1';assert not out.exists();source=BASE/'source';assert not source.exists();source.mkdir(mode=0o700)
 assert sha(PRODUCT/'roles/node/SHA256SUMS')=='7babec439ec1add1fcf2f41645e91f41bfbdb9bb5ce6ea97cfd96d8b10a94e29'
 # Freeze only cached Installer/config/PKI dependencies; no UI, DB or env copies.
 env=os.environ.copy();env.update(CGO_ENABLED='0',GOMAXPROCS='1',GOTOOLCHAIN='local',GOPROXY='off',GOSUMDB='off',GOOS='linux',GOARCH='amd64',GOCACHE=str(ROOT/'.local/cache/go'),GOTMPDIR=str(ROOT/'.local/cache/go-tmp'))
 raw=subprocess.check_output(['go','list','-mod=readonly','-deps','-json','./installer/cmd'],cwd=FROZEN,env=env).decode();decoder=json.JSONDecoder();deps={'go.mod','go.sum'};approved=json.loads((PRODUCT/'roles/node/source-files.json').read_text())
 while raw.strip():
  o,n=decoder.raw_decode(raw.lstrip());raw=raw.lstrip()[n:]
  if o.get('Module',{}).get('Path')!=MODULE:continue
  d=Path(o['Dir']);assert d.is_relative_to(FROZEN)
  for f in o.get('GoFiles',[])+o.get('EmbedFiles',[])+o.get('SFiles',[]):deps.add((d/f).relative_to(FROZEN).as_posix())
 inventory={}
 for n in sorted(deps):
  assert sha(FROZEN/n)==approved[n];dest=source/n;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(FROZEN/n,dest);inventory[n]=sha(dest)
 for p in (ROOT/'installer/controller-service').rglob('*'):
  if p.is_file() and p.suffix in ['.go','.service','.openrc']:
   n=p.relative_to(ROOT).as_posix();dest=source/n;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(p,dest);inventory[n]=sha(dest)
 for n in ['scripts/release/package-b17-service.py','installer/controller-service/controller-service.sh','documents/deployment/B17-controller-service.md']:
  p=source/n;p.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(ROOT/n,p);inventory[n]=sha(p)
 (BASE/'source-files.json').write_bytes(encode(inventory));stage=BASE/'addon-stage';stage.mkdir();subprocess.run(['go','build','-mod=readonly','-p','1','-trimpath','-buildvcs=false','-ldflags=-buildid=','-o',str(stage/'meshstrata-service'),'./installer/controller-service'],cwd=source,env=env,check=True)
 subprocess.run(['go','test','-mod=readonly','-p','1','./installer/controller-service'],cwd=source,env=env,check=True,stdout=open(BASE/'tests.log','wb'),stderr=subprocess.STDOUT)
 subprocess.run(['go','vet','-mod=readonly','./installer/controller-service'],cwd=source,env=env,check=True,stdout=open(BASE/'vet.log','wb'),stderr=subprocess.STDOUT)
 for src,dest in [('installer/controller-service/controller-service.sh','controller-service.sh'),('installer/controller-service/templates/meshstrata-controller.service','meshstrata-controller.service'),('installer/controller-service/templates/meshstrata-controller.openrc','meshstrata-controller.openrc'),('documents/deployment/B17-controller-service.md','入口说明.md')]:shutil.copyfile(source/src,stage/dest)
 (stage/'source-files.json').write_bytes(encode(inventory))
 with tarfile.open(stage/'source.tar.gz','w:gz') as t:
  for n in sorted(inventory):t.add(source/n,arcname=n,recursive=False)
 (stage/'manifest.json').write_bytes(encode(dict(Contract='meshstrata.controller-service.v1',ProductDigest=sha(PRODUCT/'roles/node/SHA256SUMS'),ControllerSHA256=sha(PRODUCT/'roles/node/meshstrata-controller'),SourceDigest=sha(stage/'source-files.json'),BaseCommit='5017722fda7b5f7b6623829da21b4ca62a2570aa',Dirty=True,GoVersion=subprocess.check_output(['go','version']).decode().strip(),Role='controller-only / resumable both; no upgrade',Trust='independent local B17 review key, not production trust')))
 names=['controller-service.sh','meshstrata-service','meshstrata-controller.service','meshstrata-controller.openrc','入口说明.md','source.tar.gz','source-files.json','manifest.json'];(stage/'SHA256SUMS').write_text(''.join(sha(stage/n)+'  '+n+'\n' for n in names));key=BASE/'signing/review-key.pem'
 subprocess.run(['openssl','pkeyutl','-sign','-rawin','-inkey',str(key),'-in',str(stage/'SHA256SUMS'),'-out',str(stage/'SHA256SUMS.sig')],check=True,capture_output=True);(stage/'review-key.pub').write_bytes(subprocess.check_output(['openssl','pkey','-in',str(key),'-pubout']))
 for p in stage.iterdir():p.chmod(0o755 if p.name in ['meshstrata-service','controller-service.sh'] else 0o644)
 stage.chmod(0o755);out.parent.mkdir(parents=True,exist_ok=True);stage.rename(out)
 archive=out.with_suffix('.tar.gz')
 with tarfile.open(archive,'w:gz') as t:t.add(out,arcname=out.name)
 pub=sha(out/'review-key.pub');tool=sha(out/'meshstrata-service');prefix=['sh',str(out/'controller-service.sh'),'--trust-key',str(out/'review-key.pub'),'--trust-key-sha256',pub,'--service-tool-sha256',tool];prod=['--product-dir',str(PRODUCT/'roles/node'),'--product-trust-key',str(PRODUCT/'review-key.pub'),'--product-trust-key-sha256','9f76c35df648cd579e126ca5ec32bb39aeeb18c14d0c856258588b5c0e2e2678'];policy=['--public-origin','https://127.0.0.1:18443','--listen','127.0.0.1:18443','--control-origin','https://127.0.0.1:18444','--control-listen','127.0.0.1:18444','--canary','127.0.0.1:19001','--tls-mode','local','--approve-local-policy']
 h=json.loads((ROOT/'.local/b17-controller-service-handoff.json').read_text());h.update(status='candidate_ready_for_independent_platform_acceptance',addon_directory=str(out),addon_archive=str(archive),addon_sha256=sha(archive),addon_archive_bytes=archive.stat().st_size,addon_public_key=str(out/'review-key.pub'),addon_public_key_sha256=pub,service_tool_sha256=tool,bootstrap_sha256=sha(out/'controller-service.sh'),addon_manifest_sha256=sha(out/'manifest.json'),addon_sha256sums_sha256=sha(out/'SHA256SUMS'),source_digest=sha(out/'source-files.json'),commands=dict(verify=prefix+['verify']+prod,check_input=prefix+['check-input']+prod+policy+['--platform','systemd'],controller_only_install=prefix+['install']+prod+policy+['--role','controller-only','--admin-input-stdin'],both_first_install=prefix+['install']+prod+policy+['--role','both','--admin-input-stdin'],both_continue=prefix+['install']+prod+['--role','both','--node-input','/private/node-setup.input','--node-ca-file','/private/control-ca.pem','--node-ca-fingerprint','APPROVED_CONTROL_CA_DER_SHA256','--api-endpoint','127.0.0.1:18443','--protect-endpoint','127.0.0.1:18444','--approve-local-policy'],controller_health=prefix+['health']+prod+['--component','controller'],node_health=prefix+['health']+prod+['--component','node'],controller_stop=prefix+['stop']+prod+['--component','controller'],node_stop=prefix+['stop']+prod+['--component','node'],controller_start=prefix+['start']+prod+['--component','controller'],node_start=prefix+['start']+prod+['--component','node'],controller_restart=prefix+['restart']+prod+['--component','controller'],node_restart=prefix+['restart']+prod+['--component','node'],status=prefix+['status']+prod),stdin='admin-input-stdin: existing bounded {username,password}0600 file/pipe; without flag hidden tty. Node input is unmodified UI meshstrata.setup.v1 existing plan/enrollment_token0600 file.',install_controller_paths=dict(user='meshstrata-controller',service='meshstrata-controller',bin='/opt/meshstrata-controller',config='/etc/meshstrata-controller/controller.json',state='/var/lib/meshstrata-controller'),light_checks='go test/vet only addon, signed verify and policy checks; no host service/account operation',updated_at=datetime.datetime.now(datetime.timezone.utc).isoformat())
 (ROOT/'.local/b17-controller-service-handoff.json').write_bytes(encode(h));print(json.dumps(h,indent=2))
if __name__=='__main__':main()
