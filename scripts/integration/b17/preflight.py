#!/usr/bin/env python3
"""Light, no service/account/state installation on this host."""
import hashlib,json,os,shutil,subprocess,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];BASE=ROOT/'.local/b17';sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
def main():
 h=json.loads((ROOT/'.local/b17-controller-service-handoff.json').read_text());out=Path(h['addon_directory']);checks=[]
 def command(argv,label,ok):
  p=subprocess.run(argv,capture_output=True,timeout=60);assert (p.returncode==0)==ok,label;checks.append(label)
 command(h['commands']['verify'],'addon_and_fixed_b16_signature_and_full_payload_verify',True)
 command(h['commands']['check_input'],'systemd_public_policy_no_mutation',True)
 a=h['commands']['check_input'].copy();a[a.index('--platform')+1]='openrc';command(a,'openrc_public_policy_no_mutation',True)
 a[a.index('--listen')+1]='127.0.0.1:443';command(a,'openrc_privileged_listener_refused_before_install',False)
 a=h['commands']['verify'].copy();a[a.index('--service-tool-sha256')+1]='0'*64;command(a,'wrong_independent_tool_pin_refused',False)
 a=h['commands']['verify'].copy();a[a.index('--product-trust-key-sha256')+1]='0'*64;command(a,'wrong_product_trust_pin_refused',False)
 a=h['commands']['verify']+['--addon-dir=/tmp/foreign'];command(a,'bootstrap_addon_override_refused',False)
 with tempfile.TemporaryDirectory(prefix='own-preflight-',dir=BASE) as tmp:
  copy=Path(tmp)/'addon';shutil.copytree(out,copy)
  with (copy/'meshstrata-controller.service').open('ab') as f:f.write(b'\n# untrusted modification\n')
  a=h['commands']['verify'].copy();a[1]=str(copy/'controller-service.sh');command(a,'modified_service_template_refused_before_any_manager_call',False)
 assert sha(Path(h['addon_archive']))==h['addon_sha256']
 assert sha(ROOT/'.local/b16rc-delivery/meshstrata-b16-local-rc1.tar.gz')==h['fixed_product']['archive_sha256']
 checks.append('addon_and_accepted_b16_archives_unchanged')
 assert b'INTERP' not in subprocess.check_output(['readelf','-l',str(out/'meshstrata-service')]);checks.append('static_linux_amd64_tool')
 # Rebuild the small addon from its own frozen source + old B16 hashed deps.
 source=BASE/'source';env=os.environ.copy();env.update(CGO_ENABLED='0',GOMAXPROCS='1',GOOS='linux',GOARCH='amd64',GOTOOLCHAIN='local',GOPROXY='off',GOSUMDB='off',GOCACHE=str(ROOT/'.local/cache/go'),GOTMPDIR=str(ROOT/'.local/cache/go-tmp'))
 rebuilt=BASE/'rebuilt-service';subprocess.run(['go','build','-mod=readonly','-p','1','-trimpath','-buildvcs=false','-ldflags=-buildid=','-o',str(rebuilt),'./installer/controller-service'],cwd=source,env=env,check=True);assert sha(rebuilt)==h['service_tool_sha256'];rebuilt.unlink();checks.append('small_addon_byte_identical_rebuild_existing_locks_no_network')
 # Unit statics use our files only. Do not invoke systemctl or rc-service here.
 systemd=BASE/'static-unit';systemd.mkdir(exist_ok=True);unit=systemd/'meshstrata-controller.service';text=(out/'meshstrata-controller.service').read_text().replace('/opt/meshstrata-controller/meshstrata-controller',str(ROOT/'.local/b16rc-delivery/meshstrata-b16-local-rc1/roles/node/meshstrata-controller'));unit.write_text(text)
 p=subprocess.run(['systemd-analyze','verify',str(unit)],capture_output=True);(BASE/'systemd-static.log').write_bytes(p.stdout+p.stderr);assert p.returncode==0;checks.append('systemd_template_static_verify_own_path_copy_only')
 subprocess.run(['sh','-n',str(out/'meshstrata-controller.openrc')],check=True);checks.append('openrc_template_shell_syntax')
 result=dict(result='pass_light_preflight_only',checks=checks,addon_archive_sha256=h['addon_sha256'],services_started=False,host_accounts_created=False,platform_runtime='independent acceptance required',unit_tests=(BASE/'tests.log').read_text(),vet_exit0=(BASE/'vet.log').read_text()=='');(BASE/'preflight-result.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result))
if __name__=='__main__':main()
