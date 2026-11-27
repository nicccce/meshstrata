#!/usr/bin/env python3
"""Q1-A ordinary dual CLI / SQLite / mTLS / locked Mihomo, private loopback only.
No SQL success injection, remote downloads, host network/time/service changes.
"""
import argparse
import base64
import contextlib
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import secrets
import shutil
import ssl
import subprocess
import tempfile
import threading
import time

ROOT=Path(__file__).resolve().parents[3]
spec=importlib.util.spec_from_file_location('q1alib',ROOT/'scripts/integration/i03c/local.py')
lib=importlib.util.module_from_spec(spec);spec.loader.exec_module(lib)
class CapturedHTTP(lib.HTTP):
    def __init__(self,*args):super().__init__(*args);self.secrets=set()
    def raw(self,*args,**kwargs):
        result=super().raw(*args,**kwargs);self.secrets.update(c.value for c in self.jar)
        if self.csrf:self.secrets.add(self.csrf)
        with contextlib.suppress(ValueError,AttributeError):
            value=json.loads(result[0]).get('csrf_token')
            if value:self.secrets.add(value)
        return result
lib.HTTP=CapturedHTTP

class Run(lib.Run):
    def fixture(self):
        folder=self.root/'tls-fixture';folder.mkdir(mode=0o700)
        p=subprocess.run(['openssl','req','-x509','-newkey','ec','-pkeyopt','ec_paramgen_curve:P-256','-nodes','-keyout',str(folder/'key.pem'),'-out',str(folder/'cert.pem'),'-days','1','-subj','/CN=test.local','-addext','basicConstraints=critical,CA:FALSE','-addext','subjectAltName=DNS:test.local'],capture_output=True,timeout=15)
        assert p.returncode==0,'fixture TLS generation failed'
        ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.minimum_version=ssl.TLSVersion.TLSv1_3;ctx.load_cert_chain(folder/'cert.pem',folder/'key.pem')
        self.reality=lib.TCP(('127.0.0.1',0),lib.Reality);self.reality.context=ctx
        threading.Thread(target=self.reality.serve_forever,daemon=True).start()
        self.destination='127.0.0.1:%d'%self.reality.server_address[1]
    def setup_cli(self,path,plan,token,expected=0):
        p=subprocess.run([str(self.agent),'setup','-config',str(path),'-input-stdin'],input=json.dumps(dict(contract='meshstrata.setup.v1',plan=plan,enrollment_token=token)).encode(),capture_output=True,timeout=60)
        log=self.root/('setup-%d.log'%len(list(self.root.glob('setup-*.log'))));lib.write(log,p.stderr)
        assert p.returncode==expected,'setup CLI unexpected exit: '+p.stderr.decode()[:240]
        if expected:return None
        return json.loads(p.stdout)
    def node_setup(self,index,next_ids):
        created=self.http.api('POST','/api/v1/nodes',dict(expected_revision=0,idempotency_key=lib.ident('issue'),name='setup %d'%index,connection_mode='direct',role='node',control_address='127.0.0.1',proxy_address='127.0.0.1'))
        self.passwords.append(created['token']);key=created['node_id'];folder=self.root/('a%d'%index);folder.mkdir(mode=0o700);lib.write(folder/'ca.pem',created['ca_pem'])
        first=self.pool();choices=dict(protocol='vless',listen_address='127.0.0.1',requested_port=0,pool_first=first,pool_last=first+3,advertise_host='127.0.0.1',reality_destination=self.destination,server_names=['test.local'],dns=dict(bootstrap=['127.0.0.1'],resolvers=['127.0.0.1'],ipv6=False),canary=dict(host='127.0.0.1',port=int(self.echo.rsplit(':',1)[1])),allowed_next_nodes=next_ids)
        material=dict(id=lib.ident('material'),purpose='reality_private_key')
        cfg=dict(state_dir=str(folder/'state'),log_level='warn',control=dict(mode='runtime',controller_url=self.node_origin,ca_file=str(folder/'ca.pem'),ca_fingerprint=created['ca_fingerprint'],node_id=key),runtime=dict(enable_v2=True,mihomo_binary=str(self.mihomo),materials=[],setup=dict(choices=choices,material=material),provisioning=dict(sockets=[],targets=[],topology=dict(local_addresses=[],protected_endpoints=[self.node_origin.removeprefix('https://'),self.origin.removeprefix('https://')],protected_networks=['198.18.0.0/16'],protected_interfaces=[]),egress_probes=[self.echo])))
        path=folder/'agent.json';lib.write(path,cfg);url='/api/v1/nodes/'+key
        info=dict(id=key,path=path,cfg=cfg);self.agents.append(info)
        unplanned=self.http.api('GET',url+'/setup');assert unplanned['state']=='unplanned'
        def plan():
            current=self.http.api('GET',url)
            body=dict(expected_revision=current['revision'],idempotency_key=lib.ident('plan'),contract='meshstrata.setup.v1',choices=choices)
            value=self.http.api('POST',url+'/setup-plan',body,status=(200,));assert self.http.api('POST',url+'/setup-plan',body,status=(200,))==value
            return value
        first_plan=plan()
        if index==1:
            reissued=self.http.api('POST',url+'/enrollment',dict(expected_revision=first_plan['node_revision'],idempotency_key=lib.ident('reenroll')))
            self.passwords.append(reissued['token'])
            self.setup_cli(path,first_plan,reissued['token'],1)
            stale=self.http.api('GET',url+'/setup');assert stale['state']=='stale' and stale['node_revision']>first_plan['node_revision']
        else:
            receipt=self.setup_cli(path,first_plan,created['token']);assert receipt['state']=='accepted'
        identity=folder/'state/identity/management-identity.json';material_path=folder/'state/setup/material.json'
        before={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in (identity,material_path)}
        current_plan=plan() if index==1 else first_plan
        if index==1:
            self.cp.stop()
            pending=lib.Owned([self.agent,'setup','-config',path,'-input-stdin'],self.root/'setup-interrupted.log',stdin=subprocess.PIPE);self.processes.append(pending)
            pending.p.stdin.write(json.dumps(dict(contract='meshstrata.setup.v1',plan=current_plan,enrollment_token='')).encode());pending.p.stdin.close()
            outbox=folder/'state/setup/outbox.json'
            def queued():
                v=json.loads(outbox.read_text());return v if v['plan']['plan']==current_plan['plan'] and v['receipt'] is None else None
            saved=lib.wait_for(queued,15);pending.stop()
            self.cp=self.launch(self.controller,self.ccfg,'controller-after-pending');lib.wait_for(lambda:self.http.api('GET','/readyz'));self.login()
            recovery=self.launch(self.agent,path,'agent-pending-recovery');lib.wait_for(lambda:json.loads(outbox.read_text())['receipt'],30)
            assert json.loads(outbox.read_text())['report']==saved['report'];recovery.stop()
            self.record('pending_report_normal_agent_restart_new_session_exact_report_receipt')
        receipt=self.setup_cli(path,current_plan,'');assert receipt['state']=='accepted' and receipt['plan']==current_plan['plan']
        self.secrets_local=getattr(self,'secrets_local',[])+[json.loads(material_path.read_text())['private']]
        assert before=={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in (identity,material_path)},'valid identity/material regenerated'
        assert self.setup_cli(path,current_plan,created['token'])==receipt,'accepted setup replay changed receipt'
        reported=self.http.api('GET',url+'/setup');assert reported['state']=='reported' and reported['prepared'] is None
        apply=dict(expected_revision=current_plan['node_revision'],idempotency_key=lib.ident('apply'),contract='meshstrata.setup.v1',plan=reported['plan'],report=reported['report'])
        lib.write(folder/'apply-input.json',apply)
        applied=self.http.api('POST',url+'/setup-apply',apply,status=(202,));assert applied['state']=='observing' and applied['prepared'] is None
        assert self.http.api('POST',url+'/setup-apply',apply,status=(202,))==applied
        wrong=dict(apply,idempotency_key=lib.ident('wrong'));bad=self.http.api('POST',url+'/setup-apply',wrong,status=(409,));assert bad['error']['code']=='REVISION_CONFLICT'
        proc=self.launch(self.agent,path,'agent-%d'%index);info['process']=proc
        ready=lib.wait_for(lambda:self.ready(key),45);hop=ready['prepared']['hop'];prep=ready['prepared']['preparation']
        assert hop['node_config']==hop['socket']==prep['sockets'][0]['pin'] and hop['dns']==prep['dns']['pin']
        info.update(dns=prep['dns'],sockets=prep['sockets'],endpoints=[hop['endpoint']],apply=apply)
        self.record('node%d_%s_identity_key_reuse_report_apply_observation_socket_pin'%(index,'reenrollment_stale_explicit_reapprove' if index else 'normal_single_plan_single_setup'))
        # Ordinary disconnect preserves forwarding state, while expired inventory
        # must withdraw ready without changing the host clock or database.
        proc.stop()
        if index==0 and not getattr(self,'skip_expiry',False):
            def expired():
                v=self.http.api('GET',url+'/setup')
                return v if v['state']=='observing' and v['prepared'] is None else None
            lib.wait_for(expired,75)
            self.record('expired_inventory_withdraws_ready_during_normal_agent_disconnect')
        # Ordinary restart reuses both local identity and accepted outbox.
        info['process']=self.launch(self.agent,path,'agent-%d-restart'%index)
        lib.wait_for(lambda:self.http.api('GET',url)['control']=='online',30)
        lib.wait_for(lambda:self.ready(key),30)
        assert before=={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in (identity,material_path)}
        return info
    def ready(self,key):
        value=self.http.api('GET','/api/v1/nodes/'+key+'/setup')
        last=getattr(self,'last_status',{})
        if last.get(key)!=value:
            lib.write(self.root/('status-'+key+'.json'),value);last[key]=value;self.last_status=last
        return value if value['state']=='ready' else None
    def scenario(self):
        self.start_controller();self.fixture();self.proxies={}
        v1=self.http.api('GET','/api/v1/capabilities');v2=self.http.api('GET','/api/v1/capabilities?contract=meshstrata.frontend.v2')
        assert v1['contract']=='meshstrata.frontend.v1' and 'setup' not in v1 and v1['journeys']['node_setup']=='unavailable'
        assert v2['setup']['api_installed'] and v2['setup']['installer']=='unavailable' and v2['journeys']['node_setup']=='unavailable'
        b=self.node_setup(0,[]);a=self.node_setup(1,[b['id']]);self.nodes=[a,b]
        env=dict(os.environ,NODE_EXTRA_CA_CERTS=str(self.root/'controller-keys/web-ca.pem'))
        p=subprocess.run(['node',str(Path(__file__).with_name('frontend.mjs'))],input=json.dumps(dict(origin=self.origin,username='admin',password=self.password,nodes=[dict(id=n['id'],apply=n['apply']) for n in [a,b]],choices=a['cfg']['runtime']['setup']['choices'],secret_file=str(self.root/'frontend-secrets.json'))).encode(),capture_output=True,env=env,timeout=45)
        lib.write(self.root/'frontend.log',p.stdout+p.stderr);assert p.returncode==0,'typed frontend adapter failed'
        self.record('actual_shared_createQuickSetup_decoder_plan_apply_replay_CAS409')
        # Existing production route worker naturally supplies the minimal two REALITY proof.
        # Explicit, separately reviewed route DNS fixture: the client compiler
        # rejects loopback literal proxies; the native test client maps test.local
        # to loopback. Keep setup Pins/keys/SNI and fixed node dial IPs unchanged.
        route_nodes=[dict(n,endpoints=[dict(ep,host='test.local') for ep in n['endpoints']]) for n in [a,b]]
        route=self.route(route_nodes);profile=self.profile('Q1-A fixture');sub,_,config=self.subscribe(route,profile)
        assert config['proxies'][0]['type']=='vless' and config['proxies'][0]['flow']=='xtls-rprx-vision'
        client,request=self.client(config);request()
        self.record('two_vless_reality_vision_standard_https_locked_mihomo_explicit_proxy_tcp_loopback')
        for node in [a,b]:
            value=self.http.api('GET','/api/v1/nodes/'+node['id']);choices=node['cfg']['runtime']['setup']['choices'];rejected=self.http.api('POST','/api/v1/nodes/'+node['id']+'/setup-plan',dict(expected_revision=value['revision'],idempotency_key=lib.ident('dependent'),contract='meshstrata.setup.v1',choices=choices),status=(409,));assert rejected['error']['code']=='DEPENDENCY_IN_USE'
        self.record('active_route_dependency_rejects_material_plan')
        # A normal rename invalidates current setup immediately without mutating its Pins.
        value=self.http.api('GET','/api/v1/nodes/'+a['id']);self.http.api('PATCH','/api/v1/nodes/'+a['id'],dict(expected_revision=value['revision'],idempotency_key=lib.ident('rename'),name='renamed'))
        status=self.http.api('GET','/api/v1/nodes/'+a['id']+'/setup');assert status['state']=='stale' and status['prepared'] is None
        self.record('node_revision_change_invalidates_ready')
        client.stop()
        return config

def main():
    parser=argparse.ArgumentParser()
    for arg in ('controller','agent','mihomo','evidence','private-root'):parser.add_argument('--'+arg,type=Path,required=True)
    parser.add_argument('--skip-inventory-expiry',action='store_true',help='only after the separate natural expiry proof is retained')
    args=parser.parse_args();os.umask(0o077);assert not args.private_root.exists();args.private_root.mkdir(mode=0o700)
    assert hashlib.sha256(args.mihomo.read_bytes()).hexdigest()==lib.LOCKED_SHA
    version=subprocess.run([str(args.mihomo.resolve()),'-v'],capture_output=True,timeout=10,check=True).stdout.decode().splitlines()[0];assert 'v1.19.33' in version
    cli_versions={name:json.loads(subprocess.run([str(getattr(args,name).resolve()),'version'],capture_output=True,timeout=10,check=True).stdout) for name in ('controller','agent')}
    run=Run(args.private_root.resolve(),args.controller.resolve(),args.agent.resolve(),args.mihomo.resolve());run.skip_expiry=args.skip_inventory_expiry
    target=lib.http.server.ThreadingHTTPServer(('127.0.0.1',0),lib.Target);echo=lib.TCP(('127.0.0.1',0),lib.Echo);run.target=target;run.echo='127.0.0.1:%d'%echo.server_address[1]
    for server in (target,echo):threading.Thread(target=server.serve_forever,daemon=True).start()
    outcome='fail'
    try:run.scenario();outcome='pass'
    finally:
        run.close()
        assert all(p.p.poll() is not None for p in run.processes),'owned product process survived cleanup'
        for info in run.agents:
            with lib.socket.socket(lib.socket.AF_UNIX) as probe:
                try:probe.connect(str(Path(info['cfg']['state_dir'])/'runtime/api/m.sock'))
                except (FileNotFoundError,ConnectionRefusedError):continue
                raise AssertionError('owned runtime API still listening after stop-runtime')
        patterns=[]
        sensitive=run.passwords+run.urls+[u.rsplit('/',1)[-1] for u in run.urls]+getattr(run,'secrets_local',[])
        sensitive += list(getattr(getattr(run,'http',None),'secrets',[]))
        if (run.root/'frontend-secrets.json').exists():sensitive += [base64.b64decode(v).decode() for v in json.loads((run.root/'frontend-secrets.json').read_text())['secrets_base64']]
        for path in run.root.glob('a*/state/setup/material.json'):sensitive.append(json.loads(path.read_text())['private'])
        for path in run.root.glob('a*/state/identity/management-identity.json'):sensitive.append(json.loads(path.read_text())['key_der'])
        for pattern in ('a*/state/runtime/api.key','a*/state/runtime/checkpoint.key'):
            for path in run.root.glob(pattern):
                raw=path.read_bytes();patterns += [raw,base64.b64encode(raw),raw.hex().encode()]
        lib.write(run.root/'private-scan-input.json',dict(secrets_base64=[base64.b64encode(v.encode()).decode() for v in sensitive if v]))
        for secret in sensitive:
            if secret:
                b=secret.encode();patterns += [b,base64.b64encode(b),b.hex().encode()]
        logs=list(run.root.rglob('*.log'));assert not any(any(pat in log.read_bytes() for pat in patterns) for log in logs),'private log secret scan failed'
        ev=dict(result=outcome,cli_versions=cli_versions,mihomo_version=version,checks=run.evidence,log_scan=dict(files=len(logs),patterns=len(patterns),findings=0),network='private loopback IPv4 TCP; client explicit proxy TUN-off; no real domestic network',mihomo_sha256=lib.LOCKED_SHA,binary_sha256={k:hashlib.sha256(getattr(args,k).read_bytes()).hexdigest() for k in ('controller','agent')})
        lib.write(args.evidence,ev)
        for server in (target,echo):server.shutdown();server.server_close()
        if hasattr(run,'reality'):run.reality.shutdown();run.reality.server_close()
        print(json.dumps(ev))
if __name__=='__main__':main()
