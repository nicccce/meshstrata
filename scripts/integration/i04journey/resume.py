#!/usr/bin/env python3
"""Resume own stopped run5 by ordinary recovery, preserving its failure files.

No direct route URL/reload/API mutation bypasses the mandatory sidebar step.
"""
import hashlib
import contextlib
import fcntl
import importlib.util
import json
import os
from pathlib import Path
import shutil
import ssl
import stat
import subprocess
import sys
import threading
import traceback
sys.dont_write_bytecode=True
spec=importlib.util.spec_from_file_location('journey',Path(__file__).with_name('local.py'))
j=importlib.util.module_from_spec(spec);spec.loader.exec_module(j)
lib=j.lib;root=j.ROOT


def refresh_expired_test_tls(old,output,cfg):
    folder=output/'browser-tls';folder.mkdir(mode=0o700)
    # These are test HTTPS identities, not node or REALITY private keys. Keep
    # the already approved keys and put new certificates only in the new run.
    keys=old/'browser-tls'
    lib.write(folder/'extensions.cnf','subjectAltName=IP:127.0.0.1\nbasicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature\nextendedKeyUsage=serverAuth\n')
    commands=[
        ['req','-x509','-key',str(keys/'ca-key.pem'),'-out',str(folder/'ca.pem'),'-days','7','-subj','/CN=Journey browser test CA','-addext','basicConstraints=critical,CA:TRUE','-addext','keyUsage=critical,keyCertSign,cRLSign'],
        ['req','-new','-key',str(keys/'web-key.pem'),'-out',str(folder/'web.csr'),'-subj','/CN=127.0.0.1'],
        ['x509','-req','-in',str(folder/'web.csr'),'-CA',str(folder/'ca.pem'),'-CAkey',str(keys/'ca-key.pem'),'-CAcreateserial','-out',str(folder/'web-cert.pem'),'-days','7','-extfile',str(folder/'extensions.cnf')],
        ['req','-x509','-key',str(old/'tls-fixture/key.pem'),'-out',str(folder/'reality-target-cert.pem'),'-days','7','-subj','/CN=test.local','-addext','basicConstraints=critical,CA:FALSE','-addext','subjectAltName=DNS:test.local'],
    ]
    for args in commands:
        p=subprocess.run(['openssl',*args],capture_output=True,timeout=15)
        assert p.returncode==0,'test TLS certificate refresh failed'
    cfg['secure'].update(tls_cert_file=str(folder/'web-cert.pem'),tls_key_file=str(keys/'web-key.pem'),web_ca_file=str(folder/'ca.pem'))
    return dict(reason='prior one-day test certificates expired before this resumed acceptance',keys_reused=True,certificates='new run only; seven days'),folder/'reality-target-cert.pem'


def main():
    os.umask(0o077)
    output=Path(sys.argv[1]).resolve();assert output.is_relative_to(root/'.local/i04journey')
    output.mkdir(mode=0o700)
    old=root/'.local/i04journey/run5'
    handoff=root/'.local/i04-batch1-nav-handoff'
    assert handoff.exists(),'owner navigation handoff not present; do not rerun original timeout'
    lib.write(output/'navigation-handoff.txt',handoff.read_text())
    # Cold copies are < 2 MiB of this fixture's own state, never a product baseline.
    # Original fail result/logs/screenshots stay unchanged. Normal recovery below
    # intentionally advances the own Controller/Agent state at its original paths.
    backup=output/'prior-state';backup.mkdir(mode=0o700)
    with contextlib.ExitStack() as locks:
        for name in ('controller','a0/state','a1/state'):
            lock=locks.enter_context(open(old/name/'process.lock','a'))
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        for name in ('controller','a0','a1'):
            # A stopped Unix listener can leave its socket inode behind. It is
            # not persistent state and cannot be copied as a regular file.
            shutil.copytree(old/name,backup/name,ignore=lambda folder,names:[name for name in names if stat.S_ISSOCK((Path(folder)/name).lstat().st_mode)])
    cfg=json.loads((old/'controller.json').read_text())
    marker=json.loads((root/'.local/i04-batch1-ui-ready').read_text())
    from artifact import select_artifact
    binary,index_hash,artifact=select_artifact(root,output,marker)
    handoff_data=json.loads(handoff.read_text())
    assert artifact['controller_sha256']==handoff_data['stable_artifact']['controller_sha256']
    tls_refresh,reality_cert=refresh_expired_test_tls(old,output,cfg)
    lib.write(output/'controller.json',cfg)
    run=j.Journey(output,binary,j.BASE/'meshstrata-agent',root/'.local/stage1-artifacts/mihomo')
    assert hashlib.sha256(run.mihomo.read_bytes()).hexdigest()==lib.LOCKED_SHA
    run.scan_roots=[old]
    run.ccfg=output/'controller.json';run.origin=cfg['secure']['public_origin'];run.node_origin=cfg['secure']['controller_url']
    original=json.loads((old/'browser-input.json').read_text());run.password=original['password'];run.passwords.append(run.password)
    run.http=lib.HTTP(run.origin,Path(cfg['secure']['web_ca_file']))
    agents={}
    for path in (old/'a0/agent.json',old/'a1/agent.json'):
        nodecfg=json.loads(path.read_text());key=nodecfg['control']['node_id']
        agents[key]=dict(id=key,path=path,cfg=nodecfg)
    run.agents=[agents[n['id']] for n in original['nodes']]
    echo_host,echo_port=cfg['secure']['egress_probes'][0].rsplit(':',1)
    dest_host,dest_port=run.agents[0]['cfg']['runtime']['setup']['choices']['reality_destination'].rsplit(':',1)
    servers=[];phase='recover_own_fixture';outcome='fail';failure=None;browser=None;download=None
    try:
        # Binding tests availability. Occupied ports fail; no foreign process is touched.
        target=lib.http.server.ThreadingHTTPServer(('127.0.0.1',0),lib.Target);servers.append(target);run.target=target
        echo=lib.TCP((echo_host,int(echo_port)),lib.Echo);servers.append(echo)
        ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.minimum_version=ssl.TLSVersion.TLSv1_3
        ctx.load_cert_chain(reality_cert,old/'tls-fixture/key.pem')
        reality=lib.TCP((dest_host,int(dest_port)),lib.Reality);reality.context=ctx;servers.append(reality)
        for server in servers:threading.Thread(target=server.serve_forever,daemon=True).start()
        run.cp=run.launch(binary,run.ccfg,'controller-resumed')
        lib.wait_for(lambda:run.http.api('GET','/readyz'));run.login()
        index,_,_=run.http.raw('GET','/',authenticated=False)
        assert hashlib.sha256(index).hexdigest()==index_hash
        run.record('updated_combined_controller_served_index_verified')
        for index,node in enumerate(run.agents):
            node['process']=run.launch(run.agent,node['path'],f'agent{index}-resumed')
            lib.wait_for(lambda:run.http.api('GET','/api/v1/nodes/'+node['id'])['control']=='online',45)
            lib.wait_for(lambda:run.current_observation(node['id']),45)
        run.record('ordinary_restart_reuses_two_own_agent_identities_and_forwarding_checkpoints')
        routes=run.http.api('GET','/api/v1/routes')['items']
        route=next(v for v in routes if v['name']=='Journey dual REALITY')
        assert route['published']
        browser_input=dict(original,private_root=str(output),resume_route=route['published'],web_cert_file=cfg['secure']['tls_cert_file'],
            frontend_asset_sha256=json.loads((output/'announced-frontend.json').read_text()))
        lib.write(output/'browser-input.json',browser_input)
        phase='real_ui_sidebar_subscription_copy';run.status(phase)
        env=dict(os.environ,LD_LIBRARY_PATH=str(root/'.local/browser-check/libs/usr/lib/x86_64-linux-gnu'),FONTCONFIG_FILE=str(root/'.local/browser-check/fonts.conf'))
        with open(output/'browser.log','wb') as log:
            p=subprocess.run(['node',str(Path(__file__).with_name('browser.mjs')),str(output/'browser-input.json')],env=env,stdout=log,stderr=log,timeout=300)
        browser=json.loads((output/'browser-result.json').read_text()) if (output/'browser-result.json').exists() else None
        assert p.returncode==0,'UI failed; see sanitized browser result'
        run.evidence+=browser['checks']
        phase='actual_clipboard_anonymous_https_download';run.status(phase)
        url=(output/'copied-url.txt').read_text();run.urls.append(url)
        assert url.startswith(run.origin+'/')
        anonymous=lib.HTTP(run.origin,Path(cfg['secure']['web_ca_file']))
        raw,headers,status=anonymous.raw('GET',url.removeprefix(run.origin),authenticated=False)
        assert headers['Cache-Control']=='no-store' and headers['Referrer-Policy']=='no-referrer'
        config=json.loads(raw);lib.write(output/'downloaded-full.json',config)
        assert config['tun']['enable'] and len(config['proxies'])==1
        assert config['proxies'][0]['type']=='vless' and config['proxies'][0]['flow']=='xtls-rprx-vision'
        download=dict(bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest(),status=status,anonymous_no_admin_cookies=True,ca_validated=True,original_default_tun=config['tun']['enable'])
        run.record('actual_ui_clipboard_anonymous_https_full_subscription_download')
        phase='locked_mihomo_two_node_forwarding';run.status(phase)
        client,request=run.client(config);request()
        download.update(original_default_tun_syntax_checked=True,actual_mode='TUN off; explicit loopback HTTP proxy; client hosts test.local=127.0.0.1',expected_body_sha256=hashlib.sha256(b'meshstrata-i03c-controlled-loopback').hexdigest())
        run.record('locked_mihomo_two_reality_vision_hops_expected_controlled_response')
        for index,node in enumerate(run.agents):
            phase=f'node{index}_causal_interruption_and_recovery'
            node['process'].stop();run.cli(run.agent,'stop-runtime',node['path'])
            lib.wait_for(lambda:run.denied(request),15)
            run.record(f'node{index}_normal_stop_runtime_breaks_actual_forwarding')
            node['process']=run.launch(run.agent,node['path'],f'agent{index}-causal-restart')
            lib.wait_for(request,45)
            run.record(f'node{index}_ordinary_restart_restores_expected_response')
        outcome='pass'
    except Exception as exc:
        lib.write(output/'private-error.txt',traceback.format_exc())
        failure=dict(first_step=phase,type=type(exc).__name__)
    finally:
        run.close()
        cleanup=all(p.p.poll() is not None for p in run.processes)
        for node in run.agents:
            with lib.socket.socket(lib.socket.AF_UNIX) as probe:
                try:probe.connect(str(Path(node['cfg']['state_dir'])/'runtime/api/m.sock'))
                except (FileNotFoundError,ConnectionRefusedError):continue
                cleanup=False
        scan=run.scan()
        if not cleanup or scan['findings']:outcome='fail';failure=dict(first_step='cleanup_or_secret_scan')
        version=subprocess.run([str(run.mihomo),'-v'],capture_output=True,check=True,timeout=10).stdout.decode().splitlines()[0]
        result=dict(result=outcome,failure=failure,checks=run.evidence,browser=browser,download=download,
            artifact=artifact,tls_fixture=tls_refresh,reused_prior_ui_proof='.local/i04journey/run5: two ready selections, route save/validate/publish, both Applied/Verified, actual published Pin readback; its failure remains fail',
            cli_versions={name:json.loads(subprocess.run([str(getattr(run,name)),'version'],capture_output=True,check=True,timeout=10).stdout) for name in ('controller','agent')},
            binary_sha256={name:hashlib.sha256(getattr(run,name).read_bytes()).hexdigest() for name in ('controller','agent')},
            mihomo_version=version,mihomo_sha256=lib.LOCKED_SHA,log_scan=scan,owned_processes_and_runtime_stopped=cleanup)
        lib.write(output/'result.json',result);run.status(outcome)
        for server in servers:server.shutdown();server.server_close()
    return 0 if outcome=='pass' else 1

if __name__=='__main__':raise SystemExit(main())
