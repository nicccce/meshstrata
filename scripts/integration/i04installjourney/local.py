#!/usr/bin/env python3
"""Run only in the own shared private network; all business writes use UI."""
import argparse,base64,contextlib,hashlib,importlib.util,json,os,re,socket,ssl,subprocess,sys,threading,time,traceback
from pathlib import Path
sys.dont_write_bytecode=True
from environment import ROOT,target,command,owned
from installer_pty import install
spec=importlib.util.spec_from_file_location('journey',ROOT/'scripts/integration/i04journey/local.py')
j=importlib.util.module_from_spec(spec);spec.loader.exec_module(j);lib=j.lib
PACKAGE=ROOT/'.local/i04-batch2-release/linux-amd64'

def service(run,name,action):
    return command(run,name,*(['systemctl',action,'meshstrata-node'] if name=='ubuntu' else ['rc-service','meshstrata-node',action]))

def main():
    p=argparse.ArgumentParser();p.add_argument('--run',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--resume-source',type=Path);a=p.parse_args()
    envrun=owned(a.run);out=a.output.resolve();assert out.parent==envrun
    os.umask(0o077);out.mkdir(mode=0o700);(out/'browser').mkdir(mode=0o700)
    pid,_=target(envrun,'ubuntu');assert os.readlink('/proc/self/ns/net')==os.readlink(f'/proc/{pid}/ns/net')
    marker=json.loads((ROOT/'.local/i04-batch2-ui-handoff.json').read_text())
    binary=Path(marker['controller_binary'])
    assert hashlib.sha256(binary.read_bytes()).hexdigest()==marker['controller_sha256']
    assert hashlib.sha256(Path(marker['frontend_manifest']).read_bytes()).hexdigest()==marker['frontend_manifest_sha256']
    manifest=json.loads(Path(marker['frontend_manifest']).read_text())
    assert all(hashlib.sha256((Path(marker['frontend_dist'])/path).read_bytes()).hexdigest()==value for path,value in manifest.items())
    assert hashlib.sha256((ROOT/'.local/i04-batch2-release/meshstrata-node-linux-amd64.tar.gz').read_bytes()).hexdigest()=='5596cf243091f3529772020775c9ab07f4eff099243276a6451fd86ef9ce51f8'
    run=j.Journey(out,binary,PACKAGE/'meshstrata-agent',PACKAGE/'mihomo')
    previous=None
    if a.resume_source:
        assert a.resume_source.resolve().parent==envrun
        previous=json.loads((a.resume_source/'browser-input.json').read_text())
    target_server=lib.http.server.ThreadingHTTPServer(('127.0.0.1',0),lib.Target)
    echo=lib.TCP(('127.0.0.1',previous['canary_port'] if previous else 0),lib.Echo);run.echo=f'127.0.0.1:{echo.server_address[1]}';run.target=target_server
    for server in (target_server,echo):threading.Thread(target=server.serve_forever,daemon=True).start()
    phase='controller_fixture';result='fail';failure=None;browser=None;download=None;installations={};bp=None
    start=time.monotonic()
    try:
        if previous:
            run.ccfg=a.resume_source/'controller.json';run.origin=previous['origin'];run.node_origin=previous['node_origin'];run.password=previous['password'];run.passwords.append(run.password)
            run.http=lib.HTTP(run.origin,a.resume_source/'browser-tls/ca.pem')
            run.cp=run.launch(binary,run.ccfg,'controller-recovered');lib.wait_for(lambda:run.http.api('GET','/readyz'));run.login()
            ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.load_cert_chain(a.resume_source/'tls-fixture/cert.pem',a.resume_source/'tls-fixture/key.pem')
            dest=previous['reality_destination'];run.destination=dest
            run.reality=lib.TCP(('127.0.0.1',int(dest.rsplit(':',1)[1])),lib.Reality);run.reality.context=ctx
            threading.Thread(target=run.reality.serve_forever,daemon=True).start()
            installations['alpine']=json.loads((a.resume_source/'result.json').read_text())['installations']['alpine']
            run.record('recovered_current_batch2_alpine_ui_install_apply_ready_prefix_ubuntu_fixture_root_fixed')
        else:run.start_controller();run.fixture()
        index,_,_=run.http.raw('GET','/',authenticated=False)
        assert hashlib.sha256(index).hexdigest()==marker['index_html_sha256']
        run.record('final_b09_controller_binary_manifest_and_served_index_verified')
        metadata=dict(root=str(ROOT),output=str(out/'browser'),output_dir=str(out),origin=run.origin,username='admin',password=run.password,
            web_cert_file=str(out/'browser-tls/web-cert.pem'),node_origin=run.node_origin,canary_port=echo.server_address[1],reality_destination=run.destination,
            pools={'alpine':run.pool(),'ubuntu':run.pool()},installer_sha256=marker['frozen_installer_sha256'],key_sha256=marker['frozen_signer_key_sha256'],frontend_asset_sha256=manifest)
        if previous:metadata.update(resume_source=str(a.resume_source),web_cert_file=previous['web_cert_file'])
        lib.write(out/'browser-input.json',metadata)
        env=dict(os.environ,LD_LIBRARY_PATH=str(ROOT/'.local/browser-check/libs/usr/lib/x86_64-linux-gnu'),FONTCONFIG_FILE=str(ROOT/'.local/browser-check/fonts.conf'))
        phase='real_ui_node_installation_and_business_journey';run.status(phase)
        with open(out/'browser.log','wb',buffering=0) as log:
            bp=subprocess.Popen(['node',str(Path(__file__).with_name('browser.mjs')),str(out/'browser-input.json')],stdout=log,stderr=log,env=env,start_new_session=True)
            deadline=time.monotonic()+900
            while bp.poll() is None and time.monotonic()<deadline:
                for name in ('alpine','ubuntu'):
                    request=out/'browser'/('install-request-'+name+'.json')
                    response=out/'browser'/('install-result-'+name+'.json')
                    if request.exists() and not response.exists():
                        phase='exact_copied_command_'+name
                        data=json.loads(request.read_text())
                        generated=json.loads(Path(data['input_file']).read_text());run.passwords.append(generated['enrollment_token'])
                        try:
                            proof,token=install(envrun,data)
                            installations[name]=proof;lib.write(response,dict(result='pass',proof=proof))
                            run.record(name+'_page_command_exact_pty_approval_real_service_and_report')
                        except Exception as exc:
                            lib.write(response,dict(result='fail',error_type=type(exc).__name__))
                            raise
                time.sleep(.15)
            assert bp.poll() is not None,'browser overall budget expired'
            browser=json.loads((out/'browser/browser-result.json').read_text())
            assert bp.returncode==0,'real UI failed; sanitized browser evidence retained'
        run.evidence+=browser['checks']
        phase='actual_clipboard_full_https_download'
        url=(out/'browser/copied-url.txt').read_text();run.urls.append(url)
        assert url.startswith(run.origin+'/')
        anonymous=lib.HTTP(run.origin,(a.resume_source if previous else out)/'browser-tls/ca.pem')
        raw,headers,status=anonymous.raw('GET',url.removeprefix(run.origin),authenticated=False)
        assert headers['Cache-Control']=='no-store' and headers['Referrer-Policy']=='no-referrer'
        cfg=json.loads(raw);lib.write(out/'downloaded-full.json',cfg)
        assert cfg['tun']['enable'] and len(cfg['proxies'])==1 and cfg['proxies'][0]['type']=='vless' and cfg['proxies'][0]['flow']=='xtls-rprx-vision'
        download=dict(bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest(),status=status,anonymous_no_admin_cookie=True,ca_validated=True)
        run.record('batch2_actual_ui_clipboard_anonymous_complete_https_subscription')
        phase='locked_mihomo_new_two_service_forwarding'
        client,request=run.client(cfg);request()
        download.update(default_tun_syntax_checked=True,actual_mode='TUN off; explicit loopback HTTP proxy; controlled client-only test.local hosts mapping')
        run.record('new_installed_ubuntu_alpine_service_chain_expected_controlled_response')
        for name in ('ubuntu','alpine'):
            phase='formal_service_causal_stop_restart_'+name
            subprocess.run(service(envrun,name,'stop'),capture_output=True,check=True,timeout=40)
            lib.wait_for(lambda:run.denied(request),15);run.record(name+'_formal_service_stop_breaks_forwarding')
            subprocess.run(service(envrun,name,'start'),capture_output=True,check=True,timeout=40)
            lib.wait_for(request,45);run.record(name+'_formal_service_start_restores_expected_response')
        result='pass'
    except Exception as exc:
        raw=traceback.format_exc()
        for secret in run.passwords+run.urls:
            if secret:raw=raw.replace(secret,'[redacted]')
        lib.write(out/'private-error.txt',re.sub(r'https?://[^\s\x22\x27<>]+','[URL redacted]',raw))
        failure=dict(first_step=phase,type=type(exc).__name__)
    finally:
        if bp and bp.poll() is None:
            try:bp.wait(8)
            except subprocess.TimeoutExpired:
                bp.terminate()
                with contextlib.suppress(subprocess.TimeoutExpired):bp.wait(8)
                if bp.poll() is None:os.killpg(bp.pid,15);bp.wait(5)
        cleanup=True
        for name in ('alpine','ubuntu'):
            _,root=target(envrun,name)
            subprocess.run(service(envrun,name,'stop'),capture_output=True,timeout=40)
            api=root/'var/lib/meshstrata-node/runtime/api/m.sock'
            with socket.socket(socket.AF_UNIX) as probe:
                try:probe.connect(str(api))
                except (FileNotFoundError,ConnectionRefusedError,PermissionError):pass
                else:cleanup=False
        run.close();cleanup=cleanup and all(p.p.poll() is not None for p in run.processes)
        for server in (target_server,echo,getattr(run,'reality',None)):
            if server:server.shutdown();server.server_close()
        patterns=[];secrets=run.passwords+run.urls+[v.rsplit('/',1)[-1] for v in run.urls]+list(getattr(run.http,'secrets',[]))
        f=out/'browser/browser-secrets.json'
        if f.exists():secrets.extend(base64.b64decode(v).decode() for v in json.loads(f.read_text())['secrets_base64'])
        for name in ('ubuntu','alpine'):
            _,root=target(envrun,name)
            for relative,key in [('var/lib/meshstrata-node/setup/material.json','private'),('var/lib/meshstrata-node/identity/management-identity.json','key_der')]:
                p=root/relative
                if p.exists():secrets.append(json.loads(p.read_text())[key])
        for secret in secrets:
            if secret:
                b=secret.encode();patterns.extend([b,base64.b64encode(b),b.hex().encode()])
        logs=list(out.rglob('*.log'));findings=[str(p.relative_to(out)) for p in logs if any(s in p.read_bytes() for s in patterns)]
        if findings or not cleanup:result='fail';failure=dict(first_step='cleanup_or_secret_scan')
        if browser is None and (out/'browser/browser-result.json').exists():browser=json.loads((out/'browser/browser-result.json').read_text())
        v=dict(result=result,failure=failure,checks=run.evidence,installations=installations,browser=browser,download=download,elapsed_seconds=round(time.monotonic()-start,3),
            controller_sha256=marker['controller_sha256'],served_index_sha256=marker['index_html_sha256'],frontend_manifest_sha256=marker['frontend_manifest_sha256'],
            package_archive_sha256='5596cf243091f3529772020775c9ab07f4eff099243276a6451fd86ef9ce51f8',
            versions={n:json.loads(subprocess.run([str(path),'version'],capture_output=True,check=True).stdout) for n,path in [('ui_controller',run.controller),('frozen_agent',run.agent),('frozen_controller',PACKAGE/'meshstrata-controller')]},
            mihomo_version=subprocess.run([str(run.mihomo),'-v'],capture_output=True,check=True).stdout.decode().strip(),
            log_scan=dict(files=len(logs),patterns=len(patterns),findings=findings),own_product_resources_stopped=cleanup,
            environment_scope='two clean distro roots, separate actual init/PID/mount/cgroup/UTS; one own shared loopback network; shared host kernel, no host services, no VM/NAT/OS TUN claim')
        lib.write(out/'result.json',v);run.status(result)
    return 0 if result=='pass' else 1
if __name__=='__main__':raise SystemExit(main())
