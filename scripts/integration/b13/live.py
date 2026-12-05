#!/usr/bin/env python3
"""Own HTTPS Controller + real compiled pages; no platform install or provider call."""
import argparse,contextlib,hashlib,importlib.util,json,os,subprocess,sys
from pathlib import Path
sys.dont_write_bytecode=True
ROOT=Path(__file__).resolve().parents[3]
spec=importlib.util.spec_from_file_location('b13_journey',ROOT/'scripts/integration/i04journey/local.py');lib=importlib.util.module_from_spec(spec);spec.loader.exec_module(lib)
p=argparse.ArgumentParser();p.add_argument('--controller',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args();os.umask(0o077);a.output.mkdir(parents=True,mode=0o700,exist_ok=False);out=a.output.resolve()
run=lib.Journey(out,a.controller.resolve(),a.controller.resolve(),ROOT/'.local/stage1-artifacts/mihomo');run.echo='127.0.0.1:%d'%lib.lib.port();result={'passed':False}
try:
 run.start_controller();served,_,_=run.http.raw('GET','/',authenticated=False);result['served_index_sha256']=hashlib.sha256(served).hexdigest();assert result['served_index_sha256']==hashlib.sha256((ROOT/'controller/internal/webui/dist/index.html').read_bytes()).hexdigest()
 lib.lib.write(out/'browser-input.json',dict(root=str(ROOT),output=str(out),origin=run.origin,password=run.password,web_cert_file=str(out/'browser-tls/web-cert.pem')))
 env=dict(os.environ,LD_LIBRARY_PATH=str(ROOT/'.local/browser-check/libs/usr/lib/x86_64-linux-gnu'),FONTCONFIG_FILE=str(ROOT/'.local/browser-check/fonts.conf'))
 cp=subprocess.run(['node',str(Path(__file__).with_name('browser.mjs')),str(out/'browser-input.json')],env=env,capture_output=True,timeout=180);lib.lib.write(out/'browser.log',cp.stdout+cp.stderr);assert cp.returncode==0
 result['browser']=json.loads((out/'browser-result.json').read_text())
 meta_path='/api/v1/nodes/'+result['browser']['node_id']+'/metadata';before=run.http.api('GET',meta_path)
 prior_csrf=run.http.csrf;run.http.csrf='invalid-csrf';denied=run.http.api('PATCH',meta_path,dict(expected_revision=before['revision'],idempotency_key='denied',country='bad',city='bad',regulation='unknown',tags=[]),status=(403,));run.http.csrf=prior_csrf;assert denied['error']['code']=='FORBIDDEN'
 anonymous=lib.lib.HTTP(run.origin,out/'browser-tls/ca.pem');denied=anonymous.api('GET',meta_path,status=(401,));assert denied['error']['code']=='UNAUTHENTICATED';assert run.http.api('GET',meta_path)==before
 result['auth_checks']=['real_missing_admin_session_401','real_invalid_csrf_403_no_mutation'];result['passed']=True;result['controller_sha256']=hashlib.sha256(a.controller.read_bytes()).hexdigest()
except Exception:print('B13 real metadata checks failed; see private browser result')
finally:
 with contextlib.suppress(Exception):run.close()
 (out/'result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n');print('B13 real metadata '+('passed' if result['passed'] else 'failed'))
raise SystemExit(0 if result['passed'] else 1)
