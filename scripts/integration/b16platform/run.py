#!/usr/bin/env python3
"""New signed medium, real native BOTH first install and narrow recovery binding."""
import argparse
import contextlib
import hashlib
import json
import os
from pathlib import Path
import pty
import secrets
import select
import shutil
import signal
import ssl
import subprocess
import sys
import threading
import time
import traceback

sys.dont_write_bytecode = True
from candidate import check, load
from environment import ROOT, boot, free, owned, sha, stop, survey, write
from support import database, managed, processes, snapshot, tls, wait


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run',type=Path,required=True)
    parser.add_argument('--platform',choices=('ubuntu','alpine'),required=True)
    parser.add_argument('--attempt',default='run1')
    args = parser.parse_args()
    assert args.attempt.isalnum()
    index, ram = owned(args.run)
    out = ram/(args.platform+'-'+args.attempt)
    assert not out.exists()
    os.umask(0o077)
    out.mkdir(mode=0o700)
    private_index = index/(args.platform+'-'+args.attempt)
    private_index.mkdir(mode=0o700)
    (private_index/'private-output').write_text(str(out)+'\n')
    began = time.monotonic()
    proof, events, servers, samples = {}, [], [], []
    phase, failure, result = 'candidate_and_capacity', None, 'fail'
    instance = browser = None
    halt, abort = threading.Event(), threading.Event()
    active = None
    monitor = None
    original_net = os.open('/proc/self/ns/net',os.O_RDONLY)
    host_flags = os.statvfs('/dev/shm').f_flag
    password = secrets.token_urlsafe(24)
    secret_values = [password]

    def event(step,**values):
        events.append(dict(step=step,seconds=round(time.monotonic()-began,6),**values))
        write(out/'events.json',events)
        print(json.dumps(dict(platform=args.platform,step=step,**values)),flush=True)

    def capacity_monitor():
        while not halt.wait(.5):
            row = dict(root=free(ROOT),ram=free(ram),tmp=free('/tmp'))
            samples.append(row)
            if row['root'] < 8<<20 or row['ram'] < 128<<20:
                abort.set()
                if active:
                    with contextlib.suppress(ProcessLookupError):os.killpg(active,signal.SIGTERM)

    def invoke(label,action,flags=(),stdin=None,expected=0):
        nonlocal active
        assert not abort.is_set()
        command = ['sh','/media/schema15/media.sh',action,*map(str,flags)]
        start = time.monotonic()
        process = instance.popen(command,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        active = process.pid
        try:
            stdout,stderr = process.communicate(stdin,timeout=180)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid,signal.SIGTERM)
            stdout,stderr = process.communicate(timeout=10)
            raise
        finally:
            active = None
        for name,raw in [('stdout',stdout),('stderr',stderr)]:
            for value in secret_values:raw=raw.replace(value.encode(),b'[redacted]')
            (out/(label+'.'+name)).write_bytes(raw)
        event(label,exit=process.returncode,duration=round(time.monotonic()-start,6))
        assert process.returncode == expected and not abort.is_set(), 'formal entry exit differs'
        if action == 'verify':return dict(exit=process.returncode)
        return json.loads(stdout.decode().strip().splitlines()[-1]) if stdout else None

    def terminal(flags,node_id):
        nonlocal active
        command = instance.command('sh','/media/schema15/media.sh','svc',*flags)
        child,fd = pty.fork()
        if child == 0:
            instance.join()
            os.execve('/usr/bin/nsenter',command,dict(PATH='/usr/sbin:/usr/bin:/sbin:/bin',TERM='dumb'))
        active = child
        raw,approved,status = bytearray(),False,None
        start = time.monotonic()
        try:
            while time.monotonic()-start < 180:
                if select.select([fd],[],[],.2)[0]:
                    with contextlib.suppress(OSError):raw.extend(os.read(fd,65536))
                if not approved and b'Type APPROVE to install this exact local policy:' in raw:
                    assert node_id.encode() in raw and b'meshstrata-node' in raw
                    os.write(fd,b'APPROVE\n')
                    approved=True
                done,value=os.waitpid(child,os.WNOHANG)
                if done:status=value;break
            assert status is not None, 'formal continuation bounded wait'
            while select.select([fd],[],[],0)[0]:
                try:chunk=os.read(fd,65536)
                except OSError:break
                if not chunk:break
                raw.extend(chunk)
        finally:
            if status is None:
                with contextlib.suppress(ProcessLookupError):os.killpg(child,signal.SIGTERM)
                os.waitpid(child,0)
            active=None
            os.close(fd)
            saved=bytes(raw)
            for value in secret_values:saved=saved.replace(value.encode(),b'[redacted]')
            (out/'continuation-PTY.log').write_bytes(saved)
        code=os.waitstatus_to_exitcode(status)
        event('formal_both_continuation',exit=code,duration=round(time.monotonic()-start,6))
        assert code == 0 and approved
        receipt=json.loads(bytes(raw).decode().strip().splitlines()[-1])
        assert receipt['state']=='both_installed' and receipt['node_installed']
        return dict(exit=code,terminal_approved=True,state=receipt['state'])

    def start_browser(script,input_file,log):
        environment=dict(os.environ,TMPDIR=str(out/'browser-tmp'),
            LD_LIBRARY_PATH=str(ROOT/'.local/browser-check/libs/usr/lib/x86_64-linux-gnu'),
            FONTCONFIG_FILE=str(ROOT/'.local/browser-check/fonts.conf'))
        return subprocess.Popen(['node',str(script),str(input_file)],env=environment,
            stdout=log,stderr=log,start_new_session=True,preexec_fn=instance.join)

    try:
        candidate=check()
        proof['candidate']={k:v for k,v in candidate.items() if k!='assets'}
        proof['budget']=survey()
        assert not proof['budget']['RAM_gap'] and free(ROOT)>=16<<20
        root=ram/(args.platform+'-root')
        assert not any((root/'opt').iterdir())
        assert all(not(root/p).exists() for p in ('etc/meshstrata-controller','etc/meshstrata-node',
            'var/lib/meshstrata-controller','var/lib/meshstrata-node'))
        phase='native_clean_boot'
        instance=boot(index,args.platform)
        descriptor=os.open('/proc/'+str(instance.pid)+'/ns/net',os.O_RDONLY)
        os.setns(descriptor);os.close(descriptor)
        mount=root/'media/schema15'
        mount.mkdir(mode=0o755)
        instance.mount('mount','--bind',candidate['directory'],mount)
        instance.mount('mount','-o','remount,bind,ro',mount)
        assert any(row.split()[1]=='/media/schema15' and 'ro' in row.split()[3].split(',')
            for row in instance.cli('cat','/proc/mounts').stdout.decode().splitlines())
        proof['manager']=instance.cli('systemctl' if args.platform=='ubuntu' else 'rc-service','--version').stdout.decode().splitlines()[0]
        proof['openssl_available']=instance.cli('sh','-c','command -v openssl',check=False).returncode==0
        if args.platform=='alpine':assert not proof['openssl_available']
        proof['clean_first_install']=True
        monitor=threading.Thread(target=capacity_monitor,daemon=True);monitor.start()
        proof['platform_formal_verify']=invoke('platform_verify','verify')
        phase='formal_media_both_first_install'
        pin=tls(out/'tls')
        for src,dst in [('ca.pem','web-ca.pem'),('web.pem','web-cert.pem'),('web.key','web-key.pem')]:
            shutil.copyfile(out/'tls'/src,root/'secure'/dst)
            (root/'secure'/dst).chmod(0o600)
        (root/'secure').chmod(0o700)
        q=load('b16platform_q1a',ROOT/'scripts/integration/i04q1a/local.py')
        lib=q.lib
        web,control=lib.port(),lib.port()
        origin,node_origin='https://127.0.0.1:'+str(web),'https://127.0.0.1:'+str(control)
        echo=lib.TCP(('127.0.0.1',0),lib.Echo)
        threading.Thread(target=echo.serve_forever,daemon=True).start();servers.append(echo)
        fixture=q.Run(out,Path(candidate['directory'])/'roles/node/meshstrata-controller',
            Path(candidate['directory'])/'roles/node/meshstrata-agent',Path(candidate['directory'])/'roles/node/mihomo')
        fixture.fixture();servers.append(fixture.reality)
        write(out/'private-session.json',dict(password=password,origin=origin,node_origin=node_origin))
        first=invoke('both_first','svc',['install','--role','both','--public-origin',origin,
            '--listen','127.0.0.1:'+str(web),'--control-origin',node_origin,'--control-listen','127.0.0.1:'+str(control),
            '--canary','127.0.0.1:'+str(echo.server_address[1]),'--tls-mode','import',
            '--tls-cert-file','/secure/web-cert.pem','--tls-key-file','/secure/web-key.pem',
            '--web-ca-file','/secure/web-ca.pem','--web-ca-fingerprint',pin,'--admin-input-stdin',
            '--approve-local-policy'],stdin=json.dumps(dict(username='admin',password=password)).encode(),expected=3)
        assert first['state']=='node_setup_required' and first['controller_installed'] and first['controller_initialized']
        proof['first_install']=first
        proof['controller']=snapshot(instance,'controller',candidate['roles']['controller']['sha256'])
        template='meshstrata-controller.'+('service' if args.platform=='ubuntu' else 'openrc')
        assert proof['controller']['template_sha256']==candidate['templates'][template]
        http=lib.HTTP(origin,root/'secure/web-ca.pem')
        http.raw('GET','/readyz',authenticated=False,status=(200,))
        body,_,_=http.raw('GET','/',authenticated=False,status=(200,))
        assert hashlib.sha256(body).hexdigest()==candidate['index_sha256']
        proof['served_index_sha256']=candidate['index_sha256']
        event('new_Controller_installed_by_entry_real_native_service_and_HTTPS')
        phase='real_UI_Node_plan_input'
        ui=out/'node-browser';ui.mkdir(mode=0o700)
        (out/'browser-tmp').mkdir(mode=0o700)
        pool=lib.port()
        while pool>65531:pool=lib.port()
        values=dict(root=str(ROOT),output=str(ui),origin=origin,password=password,node_origin=node_origin,
            pool=pool,canary_port=echo.server_address[1],reality_destination=fixture.destination,
            key_sha256=candidate['public_key_sha256'],installer_sha256=candidate['roles']['installer']['sha256'],
            release_key_file='/media/schema15/roles/node/review-key.pub',web_cert_file=str(out/'tls/web.pem'),
            candidate_assets=candidate['assets'],system='systemd' if args.platform=='ubuntu' else 'openrc',
            node_name='Schema15 fresh '+args.platform,media_both=True,observe_mode='real')
        write(out/'node-browser-input.json',values)
        with (out/'node-browser.log').open('wb') as log:
            browser=start_browser(ROOT/'scripts/integration/coremedia/node-handoff.mjs',out/'node-browser-input.json',log)
        def request_ready():
            assert browser.poll() is None,'browser exited before normal input download'
            return (ui/'install-request.json').exists()
        wait(request_ready,90)
        request=json.loads((ui/'install-request.json').read_text())
        original,ca=Path(request['input_file']),Path(request['ca_file'])
        assert original.parent==ca.parent==ui
        raw_input=json.loads(original.read_text());secret_values.append(raw_input['enrollment_token'])
        assert raw_input['plan']['node_id']==request['node_id']
        assert hashlib.sha256(ssl.PEM_cert_to_DER_cert(ca.read_text())).hexdigest()==request['ca_fingerprint']
        for src,dst in [(original,'node-setup.input'),(ca,'node-control-ca.pem')]:
            shutil.copyfile(src,root/'secure'/dst);(root/'secure'/dst).chmod(0o600)
        proof['download_input_sha256']=sha(original)
        phase='formal_both_continuation'
        proof['continuation']=terminal(['install','--role','both','--node-input','/secure/node-setup.input',
            '--node-ca-file','/secure/node-control-ca.pem','--node-ca-fingerprint',request['ca_fingerprint'],
            '--api-endpoint',origin.removeprefix('https://'),'--protect-endpoint',node_origin.removeprefix('https://')],request['node_id'])
        assert sha(original)==sha(root/'secure/node-setup.input')
        proof['agent']=snapshot(instance,'agent',candidate['roles']['agent']['sha256'])
        http.api('POST','/api/v1/auth/login',dict(username='admin',password=password),status=(204,))
        http.csrf=http.api('GET','/api/v1/auth/session')['csrf_token']
        path='/api/v1/nodes/'+request['node_id']
        setup=http.api('GET',path+'/setup')
        outbox=json.loads((root/'var/lib/meshstrata-node/setup/outbox.json').read_text())
        assert setup['state']=='reported' and setup['report']==outbox['report']['report']
        assert outbox['receipt']['state']=='accepted' and outbox['plan']['plan']==raw_input['plan']['plan']
        write(ui/'install-result.json',dict(result='pass'))
        phase='real_UI_apply_current_ready'
        assert browser.wait(timeout=100)==0
        proof['node_browser']=json.loads((ui/'result.json').read_text())
        proof['automatic_observation']=json.loads((ui/'automatic-observation.json').read_text())
        setup=http.api('GET',path+'/setup')
        assert setup['state']=='ready' and setup['prepared']['preparation']['observation']['current']
        proof['current_ready']=True
        event('real_UI_new_identity_report_apply_current_ready')
        phase='real_Settings_Logs_five_field_save_and_actual_confirmation'
        policy=dict(level='warn',file_bytes=2048,files=3,total_bytes=6144,retention_seconds=120)
        logs=out/'logs-browser';logs.mkdir(mode=0o700)
        values=dict(root=str(ROOT),output=str(logs),origin=origin,password=password,node_id=request['node_id'],
            web_cert=str(out/'tls/web.pem'),assets=candidate['assets'],action='save',policy=policy,
            session_file=str(out/'logs-browser-session.json'))
        write(out/'logs-browser-input.json',values)
        with (out/'logs-browser.log').open('wb') as log:
            browser=start_browser(ROOT/'scripts/integration/b16logpolicy/journey.mjs',out/'logs-browser-input.json',log)
        assert browser.wait(timeout=70)==0
        proof['logs_browser']=json.loads((logs/'browser-result.json').read_text())
        response=json.loads((logs/'response.json').read_text())
        def confirmed():
            value=http.api('GET',path+'/logs/policy')
            actual=value.get('actual')
            return value if value['state']=='confirmed' and actual and actual['revision']==response['revision'] and actual['policy']==policy else None
        proof['node_policy_confirmed']=wait(confirmed,35)
        ctl_state=root/'var/lib/meshstrata-controller';node_state=root/'var/lib/meshstrata-node'
        for state in (ctl_state,node_state):
            assert wait(lambda:managed(state)['record']['command']['policy']==policy)
        proof['controller_policy']=managed(ctl_state);proof['agent_policy']=managed(node_state)
        event('actual_page_saved_five_fields_both_native_roles_confirmed')
        phase='normal_cold_backup_and_empty_target_restore_new_binding'
        invoke('stop_node','svc',['stop','--component','node'])
        invoke('stop_controller','svc',['stop','--component','controller'])
        wait(lambda:not processes(instance))
        proof['cold_database']=database(ctl_state/'controller.db')
        before={str(p.relative_to(root)):sha(p) for p in [ctl_state/'controller.db',
            ctl_state/'logs/.managed-policy.json',node_state/'logs/.managed-policy.json',node_state/'identity/management-identity.json']}
        for part in ('separate-keys','backups'):
            (root/part).mkdir(mode=0o700)
        proof['keygen']=invoke('recovery_keygen','recovery',['keygen','-output','/separate-keys/profile.key'])
        proof['backup']=invoke('cold_backup','recovery',['backup','-config','/etc/meshstrata-controller/controller.json',
            '-agent-config','/etc/meshstrata-node/agent.json','-key-file','/separate-keys/profile.key',
            '-output','/backups/both.msb','-ack-services-stopped'])
        assert not(root/'srv/recovered').exists()
        receipt=invoke('empty_restore','recovery',['restore','-input','/backups/both.msb',
            '-key-file','/separate-keys/profile.key','-target','/srv/recovered',
            '-ack-snapshot-boundary','-ack-original-node-paths'])
        proof['restore']=receipt
        image=root/'srv/recovered'
        assert database(image/'controller/state/controller.db')==proof['cold_database']
        assert managed(image/'controller/state')==proof['controller_policy']
        assert len(receipt['node_views'])==1
        node_image=root/receipt['node_views'][0]['image'].lstrip('/')
        assert managed(node_image)==proof['agent_policy']
        for state in (image/'controller/state',node_image):
            assert {p.name for p in (state/'logs').iterdir()}=={'.managed-policy.json'}
        assert before=={name:sha(root/name) for name in before}
        proof['cold_source_unchanged']=True
        event('formal_new_medium_cold_backup_empty_restore_schema15_role_policy_UID_binding')
        phase='normal_original_services_restart_persistence'
        invoke('start_controller','svc',['start','--component','controller'])
        invoke('start_node','svc',['start','--component','node'])
        http.raw('GET','/readyz',status=(200,),authenticated=False)
        proof['node_policy_after_restart']=wait(confirmed,35)
        for role in ('controller','agent'):
            proof[role+'_after_restart']=snapshot(instance,role,candidate['roles'][role]['sha256'])
        proof['versions']={}
        for role,folder in [('controller','controller'),('agent','node')]:
            proof['versions'][role]=json.loads(instance.cli('/opt/meshstrata-'+folder+'/meshstrata-'+role,'version').stdout)
        proof['install_manifests']={part:sha(root/'etc'/part/'install-state.json')
            for part in ('meshstrata-controller','meshstrata-node') if(root/'etc'/part/'install-state.json').exists()}
        proof['final_status']=invoke('final_status','svc',['status'])
        result,phase='pass','complete'
    except BaseException as error:
        failure=dict(first_step=phase,type=type(error).__name__)
        (out/'private-traceback.txt').write_text(traceback.format_exc())
        event('first_breakpoint',**failure)
    finally:
        if browser and browser.poll() is None:
            browser.terminate()
            with contextlib.suppress(subprocess.TimeoutExpired):browser.wait(timeout=10)
        halt.set()
        if monitor:monitor.join(2)
        if instance:
            codes=[]
            for role in ('agent','controller'):
                try:codes.append(instance.service(role,'stop').returncode)
                except Exception:codes.append(None)
            proof['cleanup_service_stop_exits']=codes
            proof['cleanup_no_product_processes']=not processes(instance)
        for server in servers:
            with contextlib.suppress(Exception):server.shutdown();server.server_close()
        if instance:
            proof['cleanup']=stop(index,args.platform)
        os.setns(original_net);os.close(original_net)
        proof['host_RAM_flags_unchanged']=os.statvfs('/dev/shm').f_flag==host_flags
        proof['resources']=dict(samples=len(samples),root_min=min((r['root'] for r in samples),default=free(ROOT)),
            ram_min=min((r['ram'] for r in samples),default=free(ram)),budget_abort=abort.is_set())
        if result=='pass' and (not proof.get('cleanup_no_product_processes') or abort.is_set()):
            result='fail';failure=dict(first_step='cleanup_or_resource_margin',type='AssertionError')
        record=dict(result=result,platform=args.platform,phase=phase,failure=failure,proof=proof,
            seconds=round(time.monotonic()-began,6),events=events,git_writes=False)
        write(out/'result.json',record);write(private_index/'result.json',record)
        write(index/(args.platform+'-latest.json'),dict(private_index=str(private_index),result=result,failure=failure))
        write(ROOT/'.local/b16-schema15-platform-qa.json',dict(status=result,platform=args.platform,
            failure=failure,private_index=str(private_index.relative_to(ROOT))))
        print(json.dumps(dict(result=result,failure=failure)),flush=True)
    return 0 if result=='pass' else 1


if __name__=='__main__':
    raise SystemExit(main())
