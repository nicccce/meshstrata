#!/usr/bin/env python3
"""Ordinary production UI -> copied HTTPS subscription -> locked local Mihomo.

Owns only its private run directory and process handles. No SQL, page injection,
mock API, product edits, host DNS/routes, or dependency downloads.
"""
import argparse
import base64
import contextlib
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
import traceback

sys.dont_write_bytecode=True

ROOT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location('journey_q1a', ROOT/'scripts/integration/i04q1a/local.py')
q1a = importlib.util.module_from_spec(spec)
spec.loader.exec_module(q1a)
lib = q1a.lib
BASE = ROOT/'.local/stage4-artifacts/5017722fda7b5f7b6623829da21b4ca62a2570aa'


class Journey(q1a.Run):
    def start_controller(self):
        super().start_controller()
        # The installed Chromium cannot negotiate an Ed25519 TLS leaf. Import
        # an ECDSA test HTTPS identity through normal deployment config.
        self.cp.stop()
        folder=self.root/'browser-tls';folder.mkdir(mode=0o700)
        commands=[
            ['req','-x509','-newkey','ec','-pkeyopt','ec_paramgen_curve:P-256','-nodes','-keyout',str(folder/'ca-key.pem'),'-out',str(folder/'ca.pem'),'-days','1','-subj','/CN=Journey browser test CA','-addext','basicConstraints=critical,CA:TRUE','-addext','keyUsage=critical,keyCertSign,cRLSign'],
            ['req','-new','-newkey','ec','-pkeyopt','ec_paramgen_curve:P-256','-nodes','-keyout',str(folder/'web-key.pem'),'-out',str(folder/'web.csr'),'-subj','/CN=127.0.0.1'],
            ['x509','-req','-in',str(folder/'web.csr'),'-CA',str(folder/'ca.pem'),'-CAkey',str(folder/'ca-key.pem'),'-CAcreateserial','-out',str(folder/'web-cert.pem'),'-days','1','-extfile',str(folder/'extensions.cnf')],
        ]
        lib.write(folder/'extensions.cnf','subjectAltName=IP:127.0.0.1\nbasicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature\nextendedKeyUsage=serverAuth\n')
        for command in commands:
            result=subprocess.run(['openssl',*command],capture_output=True,timeout=15)
            assert result.returncode==0,'browser-compatible local TLS generation failed'
        cfg=json.loads(self.ccfg.read_text())
        cfg['secure'].update(tls_cert_file=str(folder/'web-cert.pem'),tls_key_file=str(folder/'web-key.pem'),web_ca_file=str(folder/'ca.pem'))
        lib.write(self.ccfg,cfg)
        self.cp=self.launch(self.controller,self.ccfg,'controller-browser-tls')
        self.http=lib.HTTP(self.origin,folder/'ca.pem')
        lib.wait_for(lambda:self.http.api('GET','/readyz'));self.login()
        self.record('explicit_trusted_ecdsa_https_fixture_for_installed_chromium')

    def setup_node(self, index, next_ids):
        created = self.http.api('POST', '/api/v1/nodes', dict(expected_revision=0,
            idempotency_key=lib.ident('issue'), name='Journey '+('ingress' if index else 'exit'),
            connection_mode='direct', role='node', control_address='127.0.0.1', proxy_address='127.0.0.1'))
        self.passwords.append(created['token'])
        key = created['node_id']
        folder = self.root/('a%d'%index)
        folder.mkdir(mode=0o700)
        lib.write(folder/'ca.pem', created['ca_pem'])
        first = self.pool()
        choices = dict(protocol='vless', listen_address='127.0.0.1', requested_port=0,
            pool_first=first, pool_last=first+3, advertise_host='127.0.0.1',
            reality_destination=self.destination, server_names=['test.local'],
            dns=dict(bootstrap=['127.0.0.1'], resolvers=['127.0.0.1'], ipv6=False),
            canary=dict(host='127.0.0.1', port=int(self.echo.rsplit(':',1)[1])), allowed_next_nodes=next_ids)
        cfg = dict(state_dir=str(folder/'state'), log_level='warn',
            control=dict(mode='runtime', controller_url=self.node_origin, ca_file=str(folder/'ca.pem'),
                ca_fingerprint=created['ca_fingerprint'], node_id=key),
            runtime=dict(enable_v2=True, mihomo_binary=str(self.mihomo), materials=[],
                setup=dict(choices=choices, material=dict(id=lib.ident('material'),purpose='reality_private_key')),
                provisioning=dict(sockets=[], targets=[], topology=dict(local_addresses=[],
                    protected_endpoints=[self.node_origin.removeprefix('https://'),self.origin.removeprefix('https://')],
                    protected_networks=['198.18.0.0/16'], protected_interfaces=[]), egress_probes=[self.echo])))
        path = folder/'agent.json'
        lib.write(path,cfg)
        info = dict(id=key,path=path,cfg=cfg)
        self.agents.append(info)
        node = self.http.api('GET','/api/v1/nodes/'+key)
        plan = self.http.api('POST','/api/v1/nodes/'+key+'/setup-plan',dict(expected_revision=node['revision'],
            idempotency_key=lib.ident('plan'),contract='meshstrata.setup.v1',choices=choices))
        receipt = self.setup_cli(path,plan,created['token'])
        assert receipt['state']=='accepted'
        reported = self.http.api('GET','/api/v1/nodes/'+key+'/setup')
        assert reported['state']=='reported'
        applied = self.http.api('POST','/api/v1/nodes/'+key+'/setup-apply',dict(expected_revision=plan['node_revision'],
            idempotency_key=lib.ident('apply'),contract='meshstrata.setup.v1',plan=reported['plan'],report=reported['report']))
        assert applied['state']=='observing'
        info['process'] = self.launch(self.agent,path,'agent-%d'%index)
        ready = lib.wait_for(lambda:self.ready(key),45)
        info['hop'] = ready['prepared']['hop']
        self.record('fixture_node%d_normal_cli_current_ready'%index)
        return info

    def status(self, phase, **extra):
        lib.write(self.root/'status.json',dict(phase=phase,checks=self.evidence,**extra))
        print(phase,flush=True)

    def await_artifact(self, marker, timeout):
        self.status('fixture_ready_waiting_for_combined_ui',node_count=2)
        end = time.monotonic()+timeout
        while time.monotonic()<end:
            if marker.exists():
                raw=marker.read_text().strip()
                lib.write(self.root/'ui-ready-marker.txt',raw)
                try: return json.loads(raw)
                except ValueError: return dict(raw=raw)
            time.sleep(1)
        return None

    def scan(self):
        roots=[self.root]+getattr(self,'scan_roots',[])
        sensitive=self.passwords+self.urls+[u.rsplit('/',1)[-1] for u in self.urls]
        if (self.root/'copied-url.txt').exists():
            copied=(self.root/'copied-url.txt').read_text();sensitive.extend([copied,copied.rsplit('/',1)[-1]])
        if (self.root/'browser-secrets.json').exists():
            sensitive.extend(base64.b64decode(v).decode() for v in json.loads((self.root/'browser-secrets.json').read_text())['secrets_base64'])
        sensitive+=list(getattr(self.http,'secrets',[])) if hasattr(self,'http') else []
        for p in (p for root in roots for p in root.glob('a*/state/setup/material.json')):
            sensitive.append(json.loads(p.read_text())['private'])
        for p in (p for root in roots for p in root.glob('a*/state/identity/management-identity.json')):
            sensitive.append(json.loads(p.read_text())['key_der'])
        patterns=[]
        for value in sensitive:
            if value:
                raw=value.encode();patterns.extend([raw,base64.b64encode(raw),raw.hex().encode()])
        for glob in ('a*/state/runtime/api.key','a*/state/runtime/checkpoint.key'):
            for p in (p for root in roots for p in root.glob(glob)):
                raw=p.read_bytes();patterns.extend([raw,base64.b64encode(raw),raw.hex().encode()])
        logs=[p for root in roots for p in root.rglob('*.log')]
        findings=[str(p) for p in logs if any(v in p.read_bytes() for v in patterns)]
        return dict(files=len(logs),patterns=len(patterns),findings=findings)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--private-root',type=Path,required=True)
    parser.add_argument('--marker',type=Path,default=ROOT/'.local/i04-batch1-ui-ready')
    parser.add_argument('--wait-seconds',type=int,default=900)
    parser.add_argument('--prepare-only',action='store_true')
    args=parser.parse_args()
    os.umask(0o077)
    args.private_root.mkdir(mode=0o700,parents=False,exist_ok=False)
    run=Journey(args.private_root.resolve(),BASE/'meshstrata-controller',BASE/'meshstrata-agent',ROOT/'.local/stage1-artifacts/mihomo')
    assert hashlib.sha256(run.mihomo.read_bytes()).hexdigest()==lib.LOCKED_SHA
    version=subprocess.run([str(run.mihomo),'-v'],capture_output=True,check=True,timeout=10).stdout.decode().splitlines()[0]
    target=lib.http.server.ThreadingHTTPServer(('127.0.0.1',0),lib.Target)
    echo=lib.TCP(('127.0.0.1',0),lib.Echo)
    run.target=target;run.echo='127.0.0.1:%d'%echo.server_address[1]
    for server in (target,echo): threading.Thread(target=server.serve_forever,daemon=True).start()
    phase='fixture'; outcome='fail';failure=None; artifact=None;browser_result=None;download=None
    try:
        run.start_controller();run.fixture();run.proxies={}
        b=run.setup_node(0,[]);a=run.setup_node(1,[b['id']]);run.nodes=[a,b]
        lib.write(run.root/'browser-input.json',dict(root=str(ROOT),private_root=str(run.root),origin=run.origin,
            username='admin',password=run.password,web_cert_file=str(run.root/'browser-tls/web-cert.pem'),nodes=[dict(id=n['id'],hop=n['hop']) for n in run.nodes]))
        if args.prepare_only:
            outcome='fixture_pass_ui_not_run'
        else:
            phase='artifact_wait'
            artifact=run.await_artifact(args.marker,args.wait_seconds)
            if artifact is None: outcome='waiting_for_artifact_ui_not_run'
            else:
                phase='artifact_verification'
                from artifact import select_artifact
                binary,index_hash,metadata=select_artifact(ROOT,run.root,artifact)
                run.cp.stop();run.controller=binary
                run.cp=run.launch(binary,run.ccfg,'controller-combined')
                lib.wait_for(lambda:run.http.api('GET','/readyz'))
                raw,_,_=run.http.raw('GET','/',authenticated=False)
                assert hashlib.sha256(raw).hexdigest()==index_hash,'served index hash differs from announced combined build'
                artifact=metadata;run.login()
                browser_input=json.loads((run.root/'browser-input.json').read_text())
                browser_input['frontend_asset_sha256']=json.loads((run.root/'announced-frontend.json').read_text())
                lib.write(run.root/'browser-input.json',browser_input)
                for n in run.nodes:lib.wait_for(lambda:run.ready(n['id']),45)
                run.record('combined_served_index_sha256_verified')
                phase='production_browser_journey';run.status(phase)
                env=dict(os.environ,LD_LIBRARY_PATH=str(ROOT/'.local/browser-check/libs/usr/lib/x86_64-linux-gnu'),FONTCONFIG_FILE=str(ROOT/'.local/browser-check/fonts.conf'))
                p=subprocess.run(['node',str(Path(__file__).with_name('browser.mjs')),str(run.root/'browser-input.json')],capture_output=True,env=env,timeout=300)
                lib.write(run.root/'browser.log',p.stdout+p.stderr)
                browser_result=json.loads((run.root/'browser-result.json').read_text()) if (run.root/'browser-result.json').exists() else None
                assert p.returncode==0,'production browser journey failed; see sanitized browser-result.json'
                run.evidence+=browser_result['checks']
                phase='copied_https_download'
                url=(run.root/'copied-url.txt').read_text();run.urls.append(url)
                assert url.startswith(run.origin+'/'),'copied URL not trusted same HTTPS origin'
                anonymous=lib.HTTP(run.origin,run.root/'browser-tls/ca.pem')
                raw,headers,_=anonymous.raw('GET',url.removeprefix(run.origin),authenticated=False)
                assert headers['Cache-Control']=='no-store' and headers['Referrer-Policy']=='no-referrer'
                config=json.loads(raw);lib.write(run.root/'downloaded-full.json',config)
                download=dict(sha256=hashlib.sha256(raw).hexdigest(),bytes=len(raw),status=200,
                    transport='actual UI clipboard HTTPS URL; anonymous request, no admin cookies; Controller CA validated',default_tun=config.get('tun',{}).get('enable'))
                assert config['tun']['enable'] and len(config['proxies'])==1
                assert config['proxies'][0]['type']=='vless' and config['proxies'][0]['flow']=='xtls-rprx-vision'
                run.record('actual_ui_clipboard_https_full_subscription_download')
                phase='locked_mihomo_forwarding'
                client,request=run.client(config);request()
                download.update(original_default_tun_syntax_checked=True,actual_mode='TUN off, explicit local HTTP proxy')
                run.record('two_local_agents_reality_vision_expected_controlled_response')
                # Both ordinary Agent forwarding processes are necessary for this path.
                for index,node in enumerate(run.nodes):
                    node['process'].stop();run.cli(run.agent,'stop-runtime',node['path'])
                    lib.wait_for(lambda:run.denied(request),15)
                    run.record('node%d_stop_runtime_breaks_forwarding'%index)
                    node['process']=run.launch(run.agent,node['path'],'agent%d-causal-restart'%index)
                    lib.wait_for(request,45)
                outcome='pass'
    except Exception as exc:
        # Exception text can contain capability links or wire material; retain type only.
        lib.write(run.root/'private-error.txt',traceback.format_exc())
        failure=dict(first_step=phase,error_type=type(exc).__name__,expected='complete ordinary UI journey and controlled two-node forwarding',actual='step did not complete; private state retained')
    finally:
        run.close()
        cleanup=all(p.p.poll() is not None for p in run.processes)
        for n in run.agents:
            with lib.socket.socket(lib.socket.AF_UNIX) as probe:
                try:probe.connect(str(Path(n['cfg']['state_dir'])/'runtime/api/m.sock'))
                except (FileNotFoundError,ConnectionRefusedError):continue
                cleanup=False
        scan=run.scan()
        if scan['findings']:outcome='fail';failure=dict(first_step='secret_scan',actual='log scan findings')
        if not cleanup:outcome='fail';failure=dict(first_step='cleanup',actual='owned process or runtime API still active')
        versions={name:json.loads(subprocess.run([str(getattr(run,name)),'version'],capture_output=True,check=True,timeout=10).stdout) for name in ('controller','agent')}
        result=dict(result=outcome,failure=failure,checks=run.evidence,artifact=artifact,browser=browser_result,download=download,
            cli_versions=versions,binary_sha256={name:hashlib.sha256(getattr(run,name).read_bytes()).hexdigest() for name in ('controller','agent')},
            mihomo_version=version,mihomo_sha256=lib.LOCKED_SHA,
            planned_mode='downloaded default TUN syntax check; actual client explicit HTTP proxy, TUN off; isolated hosts test.local=127.0.0.1',
            network='controlled local loopback only',log_scan=scan,owned_processes_and_runtime_stopped=cleanup)
        lib.write(run.root/'result.json',result);run.status(outcome)
        for server in (target,echo,getattr(run,'reality',None)):
            if server:server.shutdown();server.server_close()
    return 0 if outcome in ('pass','fixture_pass_ui_not_run','waiting_for_artifact_ui_not_run') else 1

if __name__=='__main__':raise SystemExit(main())
