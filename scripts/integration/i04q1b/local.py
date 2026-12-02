#!/usr/bin/env python3
"""Real offline installation inside one owned Ubuntu or Alpine namespace.
Launch THIS harness via nsenter --net only. Product service operations always
enter the separately validated mount/PID root through instance.command().
"""
import argparse
import base64
import contextlib
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import threading
import time

ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(Path(__file__).parent))
import instance
spec=importlib.util.spec_from_file_location('q1a',ROOT/'scripts/integration/i04q1a/local.py')
q1a=importlib.util.module_from_spec(spec);spec.loader.exec_module(q1a)
lib=q1a.lib

def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def secret_hashes(root):
    paths=[root/'var/lib/meshstrata-node/identity/management-identity.json',root/'var/lib/meshstrata-node/setup/material.json',root/'var/lib/meshstrata-node/runtime/checkpoint.key',root/'var/lib/meshstrata-node/runtime/api.key']
    return {str(p.relative_to(root)):(hashlib.sha256(json.loads(p.read_text())['key_der'].encode()).hexdigest() if p.name=='management-identity.json' else sha(p)) for p in paths if p.exists()}
def svc(name,action):
    return instance.command(name,*(['systemctl',action,'meshstrata-node'] if name=='ubuntu' else ['rc-service','meshstrata-node',action]))
def main():
    parser=argparse.ArgumentParser();parser.add_argument('--platform',choices=['ubuntu','alpine'],required=True);parser.add_argument('--output',type=Path,required=True);parser.add_argument('--interrupt-stages',action='store_true');args=parser.parse_args()
    pid,target=instance.target(args.platform)
    assert os.readlink('/proc/self/ns/net')==os.readlink(f'/proc/{pid}/ns/net'),'harness must run inside owned network namespace'
    root=args.output.resolve();root.mkdir(mode=0o700);root.chmod(0o700)
    package=ROOT/'.local/i04-batch2-release/linux-amd64'
    assert not (target/'etc/meshstrata-node').exists(),'clean root required'
    shutil.copytree(package,target/'offline')
    trusted=target/'trusted';trusted.mkdir(mode=0o700);shutil.copyfile(package/'review-key.pub',trusted/'release.pub')
    secure=target/'secure';secure.mkdir(mode=0o700)
    run=q1a.Run(root,package/'meshstrata-controller',package/'meshstrata-agent',package/'mihomo')
    echo=lib.TCP(('127.0.0.1',0),lib.Echo);threading.Thread(target=echo.serve_forever,daemon=True).start();run.echo='127.0.0.1:%d'%echo.server_address[1]
    result='fail';failure=None;receipt=None
    def check(label):run.record(label)
    def cli(*argv,expected=0):
        p=subprocess.run(instance.command(args.platform,*argv),capture_output=True,timeout=20)
        assert p.returncode==expected,'isolated CLI failed: '+str(argv[0])+' '+p.stderr.decode()[:200]
        return p
    def install(expected=0,interrupt=None):
        argv=instance.command(args.platform,'/bin/sh','-c','exec sh /offline/install.sh "$@" < /secure/node-setup.input','--',*flags)
        if interrupt:
            argv=['strace','-f','-e','trace=renameat2,execve','-e','inject=renameat2:delay_enter=100ms','-e','inject=execve:delay_enter=100ms','-o',str(root/('interrupt-'+interrupt[0]+'.trace')),*argv]
            stdout=open(root/('interrupt-'+interrupt[0]+'.stdout'),'wb');stderr=open(root/('interrupt-'+interrupt[0]+'.log'),'wb')
            p=subprocess.Popen(argv,stdout=stdout,stderr=stderr,start_new_session=True)
            deadline=time.monotonic()+60
            while time.monotonic()<deadline:
                if interrupt[1]():
                    os.killpg(p.pid,signal.SIGKILL);p.wait(10);stdout.close();stderr.close();check('interrupted_after_'+interrupt[0]);return
                assert p.poll() is None,'installer exited before stage '+interrupt[0]
                time.sleep(.002)
            raise AssertionError('stage interruption deadline: '+interrupt[0])
        p=subprocess.run(argv,capture_output=True,timeout=90)
        lib.write(root/('installer-%d.log'%len(list(root.glob('installer-*.log')))),p.stderr)
        assert p.returncode==expected,'installer unexpected exit: '+p.stderr.decode()[-400:]
        return json.loads(p.stdout) if expected==0 else p
    try:
        run.start_controller();run.fixture()
        created=run.http.api('POST','/api/v1/nodes',dict(expected_revision=0,idempotency_key=lib.ident('issue'),name='Q1B '+args.platform,connection_mode='direct',role='node',control_address='127.0.0.1',proxy_address='127.0.0.1'))
        run.passwords.append(created['token']);node=created['node_id'];lib.write(trusted/'controller-ca.pem',created['ca_pem'])
        first=run.pool();choices=dict(protocol='vless',listen_address='127.0.0.1',requested_port=0,pool_first=first,pool_last=first+3,advertise_host='127.0.0.1',reality_destination=run.destination,server_names=['test.local'],dns=dict(bootstrap=['127.0.0.1'],resolvers=['127.0.0.1'],ipv6=False),canary=dict(host='127.0.0.1',port=echo.server_address[1]),allowed_next_nodes=[])
        plan=run.http.api('POST','/api/v1/nodes/'+node+'/setup-plan',dict(expected_revision=1,idempotency_key=lib.ident('plan'),contract='meshstrata.setup.v1',choices=choices),status=(200,))
        lib.write(secure/'node-setup.input',dict(contract='meshstrata.setup.v1',plan=plan,enrollment_token=created['token']))
        flags=['--trust-key','/trusted/release.pub','--trust-key-sha256',sha(trusted/'release.pub'),'--installer-sha256',sha(package/'meshstrata-installer'),'--controller',run.node_origin,'--ca-file','/trusted/controller-ca.pem','--ca-fingerprint',created['ca_fingerprint'],'--api-endpoint',run.origin.removeprefix('https://'),'--protect-endpoint','127.0.0.1:1999','--approve-local-policy','--input-stdin']
        # Foreign services/data must survive a refused install byte for byte.
        unit_path=target/('etc/systemd/system/meshstrata-node.service' if args.platform=='ubuntu' else 'etc/init.d/meshstrata-node')
        sentinel=b'owned-test-foreign-service-sentinel\n';unit_path.write_bytes(sentinel);unit_path.chmod(0o755)
        denied=install(expected=1);assert b'INSTALL_EXISTING_RESOURCE_CONFLICT' in denied.stderr and unit_path.read_bytes()==sentinel;assert not (target/'etc/meshstrata-node').exists();unit_path.unlink();check('foreign_service_collision_refused_without_overwrite')
        foreign=target/'var/lib/meshstrata-node';foreign.mkdir(mode=0o700);lib.write(foreign/'identity.sentinel',sentinel)
        denied=install(expected=1);assert b'INSTALL_EXISTING_RESOURCE_CONFLICT' in denied.stderr and (foreign/'identity.sentinel').read_bytes()==sentinel;assert not (target/'etc/meshstrata-node').exists();foreign.rename(root/'preserved-foreign-test-fixture');check('foreign_state_collision_refused_without_overwrite')
        if args.interrupt_stages:
            stages=[('install_intent',lambda:(target/'etc/meshstrata-node/.meshstrata-installer').exists()),('dedicated_account_and_binary',lambda:(target/'opt/meshstrata-node/meshstrata-agent').exists()),('private_ca',lambda:(target/'etc/meshstrata-node/trust/controller-ca.pem').exists()),('local_policy',lambda:(target/'etc/meshstrata-node/agent.json').exists()),('service_template',lambda:(target/('etc/systemd/system/meshstrata-node.service' if args.platform=='ubuntu' else 'etc/init.d/meshstrata-node')).exists()),('local_reality_material',lambda:(target/'var/lib/meshstrata-node/setup/material.json').exists()),('enrolled_identity',lambda:(target/'var/lib/meshstrata-node/identity/management-identity.json').exists() and bool(json.loads((target/'var/lib/meshstrata-node/identity/management-identity.json').read_text()).get('certificate_pem'))),('runtime_checkpoint',lambda:(target/'var/lib/meshstrata-node/runtime/prepared').exists()),('public_outbox',lambda:(target/'var/lib/meshstrata-node/setup/outbox.json').exists())]
            before={}
            for stage in stages:
                if stage[1]():continue
                install(interrupt=stage)
                current=secret_hashes(target)
                for path,h in before.items():assert current[path]==h,'secret changed across interrupted resume'
                before=current
            outbox=target/'var/lib/meshstrata-node/setup/outbox.json'
            saved=json.loads(outbox.read_text())
            assert saved['receipt'] is None,'expected interrupted public pending report'
            run.cp.stop()
            subprocess.run(svc(args.platform,'start'),check=True,capture_output=True,timeout=30)
            time.sleep(.5)
            assert json.loads(outbox.read_text())['receipt'] is None
            run.cp=run.launch(run.controller,run.ccfg,'controller-after-pending')
            lib.wait_for(lambda:run.http.api('GET','/readyz'));run.login()
            lib.wait_for(lambda:json.loads(outbox.read_text())['receipt'],40)
            assert json.loads(outbox.read_text())['report']==saved['report']
            subprocess.run(svc(args.platform,'stop'),check=True,capture_output=True,timeout=30)
            check('pending_public_outbox_ordinary_service_start_offline_controller_restart_exact_receipt')
        installed=install();assert all(installed[k] for k in ('installed','service_running','setup_reported','package_verified'));receipt=installed['receipt'];check('clean_or_interrupted_install_real_agent_setup_accepted_and_init_health')
        before=secret_hashes(target);assert len(before)==4
        reported=run.http.api('GET','/api/v1/nodes/'+node+'/setup');assert reported['state']=='reported' and reported['prepared'] is None;check('accepted_report_is_separate_from_apply_and_ready')
        repeated=install();assert repeated==installed;assert before==secret_hashes(target);check('identical_reinstall_consumed_token_identity_material_checkpoint_reuse')
        # Non-private downloaded input is rejected before consuming its token.
        input_path=secure/'node-setup.input';input_path.chmod(0o644);install(expected=1);input_path.chmod(0o600);check('unrestricted_stdin_file_rejected')
        # Use an empty token after identity establishment. No token needed in argv.
        lib.write(input_path,dict(contract='meshstrata.setup.v1',plan=plan,enrollment_token=''))
        assert install()==installed;check('existing_valid_identity_accepts_empty_token')
        body=dict(expected_revision=plan['node_revision'],idempotency_key=lib.ident('apply'),contract='meshstrata.setup.v1',plan=reported['plan'],report=reported['report'])
        applied=run.http.api('POST','/api/v1/nodes/'+node+'/setup-apply',body,status=(202,));assert applied['state']=='observing'
        ready=lib.wait_for(lambda:run.ready(node),45);assert ready['prepared']['hop']['socket']==ready['prepared']['hop']['node_config'];check('real_setup_apply_and_current_observation_ready')
        # Ordinary service stop/restart must preserve identity and forwarding ledger.
        subprocess.run(svc(args.platform,'stop'),check=True,capture_output=True,timeout=30)
        p=cli('/opt/meshstrata-node/meshstrata-agent','healthcheck','-config','/etc/meshstrata-node/agent.json',expected=1)
        api=target/'var/lib/meshstrata-node/runtime/api/m.sock'
        with lib.socket.socket(lib.socket.AF_UNIX) as sock:
            try:sock.connect(str(api))
            except (FileNotFoundError,ConnectionRefusedError):pass
            else:raise AssertionError('owned kernel survived service stop')
        subprocess.run(svc(args.platform,'start'),check=True,capture_output=True,timeout=30)
        lib.wait_for(lambda:run.ready(node),45);assert secret_hashes(target)==before;check('formal_service_stop_stops_owned_kernel_start_restores_ready_same_secrets')
        subprocess.run(svc(args.platform,'restart'),check=True,capture_output=True,timeout=30);lib.wait_for(lambda:run.ready(node),45);assert secret_hashes(target)==before;check('formal_service_restart_recovers_ready_same_identity_material')
        # Repeat after listeners are applied: receipt replay must not re-run A's
        # exclusive setup or collide with the active listener/lifecycle lock.
        assert install()==installed;check('reinstall_running_applied_listener_no_reenroll_or_port_conflict')
        # Reissuing enrollment causes a real revision conflict. Old input is not
        # silently re-planned. New choices approval is required from the page.
        current=run.http.api('GET','/api/v1/nodes/'+node)
        fresh=run.http.api('POST','/api/v1/nodes/'+node+'/enrollment',dict(expected_revision=current['revision'],idempotency_key=lib.ident('reissue')))
        run.passwords.append(fresh['token'])
        status=run.http.api('GET','/api/v1/nodes/'+node+'/setup');assert status['state']=='stale' and status['prepared'] is None;check('real_controller_revision_stale_withdraws_ready_no_auto_cas')
        result='pass'
    except BaseException as exc:
        failure=str(exc)[:600]
        raise
    finally:
        with contextlib.suppress(Exception):subprocess.run(svc(args.platform,'stop'),capture_output=True,timeout=30)
        run.close();echo.shutdown();echo.server_close()
        if hasattr(run,'reality'):run.reality.shutdown();run.reality.server_close()
        secrets=run.passwords+list(getattr(getattr(run,'http',None),'secrets',[]))
        for path,field in [(target/'var/lib/meshstrata-node/setup/material.json','private'),(target/'var/lib/meshstrata-node/identity/management-identity.json','key_der')]:
            if path.exists():secrets.append(json.loads(path.read_text())[field])
        patterns=[]
        for s in secrets:
            if s:
                b=s.encode();patterns += [b,base64.b64encode(b),b.hex().encode()]
        logs=list(root.rglob('*.log'))+list(root.rglob('*.trace'))+list(root.rglob('*.stdout'))
        findings=[p.name for p in logs if any(pat in p.read_bytes() for pat in patterns)]
        evidence=dict(result=result,failure=failure,platform=args.platform,os_release=(target/'etc/os-release').read_text(),checks=run.evidence,package_sha256=sha(package/'SHA256SUMS'),manifest=json.loads((package/'manifest.json').read_bytes()),log_scan=dict(files=len(logs),patterns=len(patterns),findings=findings),network='owned isolated loopback network/PID/mount/cgroup; actual distro init; no host services',service_stopped=True)
        lib.write(root/'result.json',evidence)
        assert not findings,'secret scan findings'
        print(json.dumps(dict(result=result,platform=args.platform,checks=len(run.evidence),evidence=str(root/'result.json'))))
if __name__=='__main__':main()
