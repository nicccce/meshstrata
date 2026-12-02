#!/usr/bin/env python3
"""New core release data only. All server/recovery CLIs run in an OWN distro
root with a private PID/network namespace. No existing deployment or evidence.
"""
import argparse,base64,contextlib,hashlib,importlib.util,json,os,secrets,shutil,signal,socket,sqlite3,subprocess,sys,threading,time,traceback,tarfile,stat
from pathlib import Path
sys.dont_write_bytecode=True
ROOT=Path(__file__).resolve().parents[3]
spec=importlib.util.spec_from_file_location('q1alib',ROOT/'scripts/integration/i04q1a/local.py');q1a=importlib.util.module_from_spec(spec);spec.loader.exec_module(q1a);lib=q1a.lib
PACKAGE=ROOT/'.local/i04-batch2-release/linux-amd64';TOOL=Path(os.environ.get('B18_RECOVERY_BINARY',str(ROOT/'.local/b18/bin/meshstrata-recovery')));KEY_SHA='19b1d268fa2017621979f476748e920e37b4ef140fdddfa5d0a13bf612a77189'
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
class Run(q1a.Run):
    def __init__(self,root,rootfs):
        super().__init__(root,PACKAGE/'meshstrata-controller',PACKAGE/'meshstrata-agent',PACKAGE/'mihomo');self.rootfs=rootfs;self.platform='alpine' if 'alpine' in rootfs.name else 'ubuntu'
    def command(self,*args):return ['chroot',str(self.rootfs),*map(str,args)]
    def cli(self,binary,action,cfg,data=None):
        proc=subprocess.run(self.command(binary,action,'-config',cfg),input=json.dumps(data).encode() if data else b'',capture_output=True,timeout=35)
        assert proc.returncode==0,'ordinary CLI rejected: '+action+' '+proc.stderr.decode()[:200]
    def launch(self,binary,cfg,label):
        process=lib.Owned(self.command(binary,'run','-config',cfg),self.root/(label+'.log'));self.processes.append(process);return process
    def node(self,index,next_ids):
        created=self.http.api('POST','/api/v1/nodes',dict(expected_revision=0,idempotency_key=lib.ident('issue'),name='B18 new '+str(index),connection_mode='direct',role='node',control_address='127.0.0.1',proxy_address='127.0.0.1'));self.passwords.append(created['token'])
        folder=self.root/('a'+str(index));folder.mkdir(mode=0o700);lib.write(folder/'ca.pem',created['ca_pem']);first=self.pool();key=created['node_id']
        choices=dict(protocol='vless',listen_address='127.0.0.1',requested_port=0,pool_first=first,pool_last=first+3,advertise_host='127.0.0.1',reality_destination=self.destination,server_names=['test.local'],dns=dict(bootstrap=['127.0.0.1'],resolvers=['127.0.0.1'],ipv6=False),canary=dict(host='127.0.0.1',port=int(self.echo.rsplit(':',1)[1])),allowed_next_nodes=next_ids)
        cfg=dict(state_dir='/state/'+self.root.parent.name+'/a'+str(index),log_level='warn',control=dict(mode='runtime',controller_url=self.node_origin,ca_file=str(folder/'ca.pem'),ca_fingerprint=created['ca_fingerprint'],node_id=key),runtime=dict(enable_v2=True,mihomo_binary=str(self.mihomo),materials=[],setup=dict(choices=choices,material=dict(id=lib.ident('material'),purpose='reality_private_key')),provisioning=dict(sockets=[],targets=[],topology=dict(local_addresses=[],protected_endpoints=[self.node_origin.removeprefix('https://'),self.origin.removeprefix('https://')],protected_networks=['198.18.0.0/16'],protected_interfaces=[]),egress_probes=[self.echo])))
        path=folder/'agent.json';lib.write(path,cfg);plan=self.http.api('POST','/api/v1/nodes/'+key+'/setup-plan',dict(expected_revision=1,idempotency_key=lib.ident('plan'),contract='meshstrata.setup.v1',choices=choices))
        proc=subprocess.run(self.command(self.agent,'setup','-config',path,'-input-stdin'),input=json.dumps(dict(contract='meshstrata.setup.v1',plan=plan,enrollment_token=created['token'])).encode(),capture_output=True,timeout=65);lib.write(self.root/('setup-'+str(index)+'.log'),proc.stderr);assert proc.returncode==0,'ordinary setup failed'
        reported=self.http.api('GET','/api/v1/nodes/'+key+'/setup');self.http.api('POST','/api/v1/nodes/'+key+'/setup-apply',dict(expected_revision=plan['node_revision'],idempotency_key=lib.ident('apply'),contract='meshstrata.setup.v1',plan=reported['plan'],report=reported['report']))
        process=self.launch(self.agent,path,'agent-'+str(index));ready=lib.wait_for(lambda:self.ready(key),45);prep=ready['prepared']['preparation'];info=dict(id=key,path=path,cfg=cfg,process=process,dns=prep['dns'],sockets=prep['sockets'],endpoints=[dict(ready['prepared']['hop']['endpoint'],host='test.local')]);self.agents.append(info);return info
    def denied_client(self,config):
        cfg=json.loads(json.dumps(config));port=lib.port();cfg['hosts']={'test.local':'127.0.0.1'};cfg['dns']['use-hosts']=True;cfg['tun']={'enable':False};cfg['mixed-port']=port;cfg['bind-address']='127.0.0.1';cfg['dns']['listen']='127.0.0.1:%d'%lib.port();cfg['log-level']='silent'
        folder=self.root/lib.ident('deniedclient');folder.mkdir(mode=0o700);lib.write(folder/'config.json',cfg)
        proc=lib.Owned([self.mihomo,'-d',folder,'-f',folder/'config.json'],folder/'kernel.log');self.processes.append(proc)
        def listening():
            with socket.create_connection(('127.0.0.1',port),timeout=1):return True
        lib.wait_for(listening,10)
        def request():
            assert proc.p.poll() is None,'client proxy unexpectedly exited'
            with socket.create_connection(('127.0.0.1',port),timeout=3) as sock:
                target=self.target.server_address[1];sock.sendall(('GET http://127.0.0.1:%d/ HTTP/1.1\r\nHost: 127.0.0.1:%d\r\nConnection: close\r\n\r\n'%(target,target)).encode());raw=b''
                while data:=sock.recv(4096):
                    raw+=data
                    if b'meshstrata-i03c-controlled-loopback' in raw:break
                assert b'meshstrata-i03c-controlled-loopback' in raw,'revoked client did not reach controlled target'
                return True
        return proc,request
    def physical(self,path):
        path=Path(path)
        return self.rootfs/str(path).lstrip('/') if str(path).startswith('/state/') else path
    def view(self,dest,label,node_roots=None):
        image=ROOT/'.local/b18/targetroots'/self.root.parent.name/label;assert not image.exists();image.mkdir(parents=True,mode=0o700)
        with tarfile.open(ROOT/'.local/b18/input'/(self.platform+'-rootfs.tar.gz')) as archive:archive.extractall(image,filter='fully_trusted')
        def command(*args):subprocess.run(list(map(str,args)),check=True,capture_output=True,timeout=20)
        for directory in ('proc','sys','dev','tmp'):(image/directory).mkdir(exist_ok=True)
        command('mount','-t','proc','proc',image/'proc');command('mount','--bind',image/'proc/sys',image/'proc/sys');command('mount','-o','remount,bind,ro',image/'proc/sys');command('mount','-t','sysfs','-o','ro,nosuid,nodev,noexec','sysfs',image/'sys')
        command('mount','-t','tmpfs','-o','mode=755','tmpfs',image/'dev')
        for name,minor in [('null',3),('zero',5),('random',8),('urandom',9)]:
            os.mknod(image/'dev'/name,stat.S_IFCHR|0o666,os.makedev(1,minor));(image/'dev'/name).chmod(0o666)
        (image/'dev/fd').symlink_to('/proc/self/fd');(image/'tmp').chmod(0o1777)
        for source in (ROOT/'.local/b18/work',ROOT/'.local/b18/bin',PACKAGE,ROOT/'.local/b18-release/linux-amd64'):
            target=image/str(source).lstrip('/');target.mkdir(parents=True,exist_ok=True);command('mount','--bind',source,target)
            if source.name!='work':command('mount','-o','remount,bind,ro',target)
        views=[]
        for source_root in (node_roots or [dest]):views.extend(json.loads((source_root/'restore-receipt.json').read_bytes()).get('node_views',[]))
        assert len(views)==2
        for mapping in views:
            original=Path(mapping['required_state_path']);assert str(original).startswith('/state/'+self.root.parent.name+'/')
            target=image/str(original).lstrip('/');assert not target.exists(),'refuse hiding existing node state in a recovery view'
            target.mkdir(parents=True,mode=0o700);command('mount','--bind',mapping['image'],target)
        self.rootfs=image
    def stop_nodes(self):
        for info in self.agents:info['process'].stop();self.cli(self.agent,'stop-runtime',info['path'])
    def start_nodes(self,infos=None):
        for i,info in enumerate(infos or self.agents):info['process']=self.launch(self.agent,info['path'],'agent-restart-'+str(len(self.processes))+'-'+str(i))
        for info in (infos or self.agents):lib.wait_for(lambda:self.http.api('GET','/api/v1/nodes/'+info['id'])['control']=='online',35)

def main():
    p=argparse.ArgumentParser();p.add_argument('--platform',choices=['ubuntu','alpine'],required=True);p.add_argument('--rootfs',type=Path,required=True);p.add_argument('--name',required=True);a=p.parse_args()
    assert a.name.isalnum();assert a.rootfs.resolve()==ROOT/'.local/b18'/(a.platform+'-root');assert socket.gethostname()=='b18-'+a.platform
    root=ROOT/'.local/b18/work'/a.name;assert not root.exists();root.mkdir(mode=0o700)
    source=root/'source';source.mkdir(mode=0o700);archives=root/'archives';archives.mkdir(mode=0o700);keys=root/'keys';keys.mkdir(mode=0o700)
    run=Run(source,a.rootfs);records=[];clients=[];restored=[];timing={};result='fail';failure=None;phase='fixture';begin=time.monotonic()
    target=lib.http.server.ThreadingHTTPServer(('127.0.0.1',0),lib.Target);echo=lib.TCP(('127.0.0.1',0),lib.Echo);run.target=target;run.echo='127.0.0.1:%d'%echo.server_address[1]
    for server in (target,echo):threading.Thread(target=server.serve_forever,daemon=True).start()
    def check(s):records.append(s);print(s,flush=True)
    trust=['-release-dir',str(PACKAGE),'-trust-key',str(PACKAGE/'review-key.pub'),'-trust-key-sha256',KEY_SHA]
    key=keys/'recovery.key';archive_a=archives/'before-revoke.msb';archive_b=archives/'after-revoke.msb'
    def tool(action,flags,ok=True):
        t=time.monotonic();proc=subprocess.run(run.command(TOOL,action,*flags),capture_output=True,timeout=100)
        lib.write(root/('tool-%d.log'%len(list(root.glob('tool-*.log')))),proc.stderr)
        assert (proc.returncode==0)==ok,'recovery tool unexpected result: '+proc.stderr.decode()[:240]
        if ok:
            data=json.loads(proc.stdout);timing.setdefault(action,[]).append(round(time.monotonic()-t,3));return data
        return proc
    def backup(path,ok=True,config=None,agent_paths=None):
        flags=[*trust,'-config',str(config or run.ccfg),'-key-file',str(key),'-output',str(path),'-ack-services-stopped']
        for path in (agent_paths if agent_paths is not None else [n['path'] for n in nodes]):flags+=['-agent-config',str(path)]
        return tool('backup',flags,ok)
    def restore(path,dest,ok=True,key_path=None,extra=None):
        return tool('restore',[*(extra or trust),'-input',str(path),'-key-file',str(key_path or key),'-target',str(dest),'-ack-snapshot-boundary','-ack-original-node-paths'],ok)
    def stop_current():
        run.stop_nodes();run.cp.stop()
        for client in clients:client.stop()
    def start_restored(dest,password,label,node_roots=None):
        run.view(dest,label,node_roots)
        run.ccfg=dest/'controller/config.json';run.password=password
        run.cp=run.launch(run.controller,run.ccfg,'controller-'+label);lib.wait_for(lambda:run.http.api('GET','/readyz'))
        # Restored admin sessions are invalidated; password snapshot remains.
        run.http.api('GET','/api/v1/auth/session',status=(401,));run.login();check(label+'_old_admin_session_rejected_ordinary_login_valid')
        new=[]
        for i,old in enumerate(nodes):
            path=(node_roots[i]/'agent-000/config.json') if node_roots else dest/('agent-%03d'%i)/'config.json';cfg=json.loads(path.read_text());info=dict(old,path=path,cfg=cfg);new.append(info)
            original=Path(old['cfg']['state_dir'])
            for rel in ('identity/management-identity.json','setup/material.json','runtime/checkpoint.key','runtime/api.key','runtime/checkpoint/checkpoint.aead','runtime/checkpoint/initialized.aead'):
                assert sha(run.physical(cfg['state_dir'])/rel)==snapshot_hashes[label][i][rel],'persistent node bytes changed at restore'
        run.agents=new;run.start_nodes();restored.extend(new)
        for n in new:lib.wait_for(lambda:run.current_observation(n['id']),45)
        route_read=run.http.api('GET','/api/v1/routes/'+route['id']);assert route_read['published']==route
        check(label+'_same_node_identity_reconnected_current_observation_published_pin_readback')
    def snapshot_nodes():
        return [{rel:sha(run.physical(n['cfg']['state_dir'])/rel) for rel in ('identity/management-identity.json','setup/material.json','runtime/checkpoint.key','runtime/api.key','runtime/checkpoint/checkpoint.aead','runtime/checkpoint/initialized.aead')} for n in nodes]
    snapshot_hashes={}
    try:
        tool('keygen',['-output',str(key)]);tool('keygen',['-output',str(key)],False)
        (run.rootfs/'state'/root.name).mkdir(parents=True,mode=0o700);run.start_controller();run.fixture();old_password=run.password
        exit_node=run.node(0,[]);ingress=run.node(1,[exit_node['id']]);nodes=run.agents.copy()
        route=run.route([ingress,exit_node]);profile=run.profile('B18 new rule profile');keep,old_url,keepcfg=run.subscribe(route,profile,expiry=7200);drop,drop_url,dropcfg=run.subscribe(route,profile,expiry=7200)
        keep_client,keep_request=run.client(keepcfg);drop_client,drop_request=run.client(dropcfg);clients.extend([keep_client,drop_client]);keep_request();drop_request();check('new_sqlite_mtls_two_reality_nodes_published_route_two_subscriptions_real_tcp')
        phase='live_backup_refusal';busy=archives/'busy.msb';assert b'BACKUP_SOURCE_BUSY' in backup(busy,False).stderr;assert not busy.exists();check('running_controller_agent_lifecycle_locks_refuse_backup')
        # Crash leaves a real committed WAL. Product locks are released by OS;
        # each node/runtime is still stopped explicitly before the cold copy.
        run.cp.p.kill();run.cp.p.wait(10);run.cp.stop()
        for n in nodes:n['process'].stop()
        kernel_busy=archives/'kernel-live.msb';assert b'BACKUP_SOURCE_BUSY' in backup(kernel_busy,False).stderr;assert not kernel_busy.exists();check('stopped_agents_with_live_owned_kernel_refuse_cold_backup')
        for n in nodes:run.cli(run.agent,'stop-runtime',n['path'])
        wal=Path(json.loads(run.ccfg.read_text())['state_dir'])/'controller.db-wal';assert wal.exists() and wal.stat().st_size>0
        wal_hash=sha(wal);db_path=wal.with_name('controller.db');db_hash=sha(db_path);phase='backup_before_revoke';a_meta=backup(archive_a);assert sha(wal)==wal_hash and sha(db_path)==db_hash
        snapshot_hashes['old']=snapshot_nodes();check('cold_backup_includes_crash_committed_wal_without_mutating_source')
        source_config=run.ccfg;run.cp=run.launch(run.controller,run.ccfg,'controller-source-restart');lib.wait_for(lambda:run.http.api('GET','/readyz'));run.login();run.start_nodes(nodes)
        old=run.http.api('GET','/api/v1/subscriptions/'+drop['id']);run.http.api('DELETE','/api/v1/subscriptions/'+drop['id'],dict(expected_revision=old['revision'],idempotency_key=lib.ident('delete')))
        run.fetch(drop_url,(404,));lib.wait_for(lambda:run.denied(drop_request),15)
        def cleaned():
            v=run.http.api('GET','/api/v1/subscriptions/'+drop['id']);return v if all(o['cleanup']=='confirmed' for o in v['operations']) else None
        lib.wait_for(cleaned,90);keep_request()
        active=run.http.api('GET','/api/v1/subscriptions/'+keep['id']);run.http.api('POST','/api/v1/subscriptions/'+keep['id']+'/reset-token',dict(expected_revision=active['revision'],idempotency_key=lib.ident('reset')));new_url=run.copy(keep['id']);run.fetch(old_url,(404,));run.fetch(new_url)
        new_password=secrets.token_urlsafe(24);run.passwords.append(new_password);run.http.api('POST','/api/v1/auth/password',dict(current_password=old_password,new_password=new_password),status=(204,));run.password=new_password;run.login();check('ordinary_api_revocation_cleanup_token_reset_and_admin_password_change')
        phase='backup_after_revoke';run.stop_nodes();run.cp.stop();b_meta=backup(archive_b);snapshot_hashes['b']=snapshot_nodes();snapshot_hashes['bi']=snapshot_hashes['b'];lib.write(root/'private-input.json',dict(old_password=old_password,new_password=new_password,old_url=old_url,new_url=new_url,drop_url=drop_url,keepcfg=keepcfg,dropcfg=dropcfg,snapshot_hashes=snapshot_hashes));check('coordinated_post_revocation_backup_with_matching_identity_material_checkpoint_tombstones')
        # Authentication errors and existing healthy targets never publish.
        badkey=keys/'wrong.key';tool('keygen',['-output',str(badkey)]);bad=root/'bad-key-target';assert b'BACKUP_INVALID_OR_WRONG_KEY' in restore(archive_b,bad,False,badkey).stderr;assert not bad.exists()
        corrupt=archives/'corrupt.msb';raw=bytearray(archive_b.read_bytes());raw[-1]^=1;lib.write(corrupt,bytes(raw));bad=root/'bad-corrupt-target';restore(corrupt,bad,False);assert not bad.exists();check('wrong_recovery_key_and_corrupt_archive_rejected_before_target_publication')
        healthy=root/'healthy';healthy.mkdir(mode=0o700);lib.write(healthy/'sentinel',b'healthy existing instance');restore(archive_b,healthy,False);assert (healthy/'sentinel').read_bytes()==b'healthy existing instance';check('existing_healthy_target_refused_without_overwrite')
        # Deliberately malformed COPIES, never mutate the real source instance.
        wrong_cfg=json.loads(source_config.read_text());wrong_master=keys/'wrong-master.key';lib.write(wrong_master,secrets.token_bytes(32));wrong_cfg['secure']['key_files'][wrong_cfg['secure']['current_key_id']]=str(wrong_master);wrong_config=root/'wrong-controller.json';lib.write(wrong_config,wrong_cfg);backup(archives/'wrong-master.msb',False,wrong_config);assert not (archives/'wrong-master.msb').exists();check('mismatched_database_master_key_refused_no_rekey_or_partial_archive')
        version_state=root/'wrong-version-state';version_state.mkdir(mode=0o700);shutil.copy2(db_path,version_state/'controller.db');lib.write(version_state/'process.lock',b'')
        con=sqlite3.connect(version_state/'controller.db');con.execute('INSERT INTO schema_migrations(version) VALUES(99)');con.commit();con.close();wrong_cfg=json.loads(source_config.read_text());wrong_cfg['state_dir']=str(version_state);wrong_config=root/'wrong-version.json';lib.write(wrong_config,wrong_cfg);backup(archives/'wrong-version.msb',False,wrong_config);assert not (archives/'wrong-version.msb').exists();check('newer_gapped_schema_copy_refused_without_migration')
        # A different authenticated release is not interchangeable with the
        # exact product release pinned inside the encrypted backup.
        alternate=root/'alternate-release';shutil.copytree(PACKAGE,alternate,copy_function=shutil.copyfile)
        manifest=json.loads((alternate/'manifest.json').read_bytes());manifest['version']='b18-authenticated-other-release';lib.write(alternate/'manifest.json',manifest)
        sums=''.join(sha(alternate/line.split('  ',1)[1])+'  '+line.split('  ',1)[1]+'\n' for line in (alternate/'SHA256SUMS').read_text().splitlines());lib.write(alternate/'SHA256SUMS',sums)
        signer=keys/'test-signing.pem';public=keys/'test-signing.pub'
        subprocess.run(['openssl','genpkey','-algorithm','ED25519','-out',str(signer)],check=True,capture_output=True);signer.chmod(0o600)
        subprocess.run(['openssl','pkey','-in',str(signer),'-pubout','-out',str(public)],check=True,capture_output=True)
        subprocess.run(['openssl','pkeyutl','-sign','-rawin','-inkey',str(signer),'-in',str(alternate/'SHA256SUMS'),'-out',str(alternate/'SHA256SUMS.sig')],check=True,capture_output=True)
        other_trust=['-release-dir',str(alternate),'-trust-key',str(public),'-trust-key-sha256',sha(public)]
        denied=root/'wrong-release-target';assert b'BACKUP_VERSION_OR_RELEASE_MISMATCH' in restore(archive_b,denied,False,extra=other_trust).stderr;assert not denied.exists();check('different_authenticated_release_manifest_refused_before_restore')
        # Native checkpoint-key corruption is checked on a COPY, not repaired.
        fault=root/'fault-node';shutil.copytree(run.physical(nodes[0]['cfg']['state_dir']),fault,ignore=lambda folder,names:[name for name in names if stat.S_ISSOCK(os.lstat(Path(folder)/name).st_mode)])
        lib.write(fault/'runtime/checkpoint.key',secrets.token_bytes(32));fault_cfg=json.loads(nodes[0]['path'].read_bytes());fault_cfg['state_dir']=str(fault);fault_config=root/'fault-agent.json';lib.write(fault_config,fault_cfg)
        bad=archives/'bad-node-key.msb';backup(bad,False,agent_paths=[fault_config,nodes[1]['path']]);assert not bad.exists();assert snapshot_nodes()==snapshot_hashes['b'];check('native_node_checkpoint_wrong_key_refused_without_mutating_source_or_creating_archive')
        # Practical multi-host collection: Controller-only and per-node local
        # archives are made while ALL source services remain stopped.
        controller_archive=archives/'controller-only.msb';backup(controller_archive,agent_paths=[])
        node_roots=[]
        for i,n in enumerate(nodes):
            path=archives/('node-%d.msb'%i);tool('backup',[*trust,'-agent-config',str(n['path']),'-key-file',str(key),'-output',str(path),'-ack-services-stopped'])
            target_node=root/('rn%d'%i);metadata=restore(path,target_node);assert metadata['components']==1 and not metadata['admin_sessions_invalidated'];node_roots.append(target_node)
        check('controller_only_and_per_node_local_archives_restore_separately_in_same_cold_window')
        phase='restore_post_revocation';dest=root/'rb';b_restore=restore(controller_archive,dest);start_restored(dest,new_password,'b',node_roots)
        run.fetch(drop_url,(404,));run.fetch(old_url,(404,));raw,_,_=run.fetch(new_url);assert json.loads(raw)['proxies']==keepcfg['proxies'];value=run.http.api('GET','/api/v1/subscriptions/'+drop['id']);assert value['revoked_at'] is not None
        keep_client,keep_request=run.client(json.loads(raw));drop_client,drop_request=run.denied_client(dropcfg);clients.extend([keep_client,drop_client]);keep_request();assert run.denied(drop_request)
        check('restored_post_revocation_admin_node_route_subscription_readable_keep_tcp_valid_revoked_url_and_old_client_denied')
        phase='interrupted_restore';stop_current();interrupted=root/'rbi'
        flags=[*trust,'-input',str(archive_b),'-key-file',str(key),'-target',str(interrupted),'-ack-snapshot-boundary','-ack-original-node-paths']
        before=set(root.glob('.meshstrata-restore-*'));outlog=open(root/'interrupted-restore.log','wb');trace=root/'interrupted-restore.trace'
        proc=subprocess.Popen(['strace','-f','-e','trace=renameat2','-e','inject=renameat2:delay_enter=2s','-o',str(trace),*run.command(TOOL,'restore',*flags)],stdout=outlog,stderr=outlog,start_new_session=True)
        deadline=time.monotonic()+80
        while time.monotonic()<deadline:
            stages=set(root.glob('.meshstrata-restore-*'))-before
            if stages and any((p/'restore-receipt.json').exists() for p in stages):break
            assert proc.poll() is None,'restore exited before interruption point';time.sleep(.01)
        else:raise AssertionError('interruption point unavailable')
        os.killpg(proc.pid,signal.SIGKILL);proc.wait(10);outlog.close();assert not interrupted.exists();restore(archive_b,interrupted);start_restored(interrupted,new_password,'bi');run.fetch(drop_url,(404,));run.fetch(old_url,(404,));raw,_,_=run.fetch(new_url);client,request=run.client(json.loads(raw));clients.append(client);request();check('interrupted_staged_restore_published_no_partial_target_fresh_retry_native_api_and_tcp_recover')
        phase='old_snapshot_boundary';stop_current();old_dest=root/'rold';restore(archive_a,old_dest);start_restored(old_dest,old_password,'old')
        run.fetch(new_url,(404,));raw,_,_=run.fetch(old_url);run.fetch(drop_url);old_active=run.http.api('GET','/api/v1/subscriptions/'+drop['id']);assert old_active['revoked_at'] is None
        old_client,old_request=run.client(dropcfg);clients.append(old_client);old_request();check('isolated_old_snapshot_proves_post_snapshot_revocation_token_reset_and_password_change_are_not_known_no_freshness_claim')
        result='pass'
    except Exception as exc:
        failure=dict(phase=phase,type=type(exc).__name__);lib.write(root/'private-error.txt',traceback.format_exc());print(json.dumps(dict(result='fail',failure=failure)),flush=True)
    finally:
        cleanup=True
        with contextlib.suppress(Exception):run.stop_nodes()
        for process in reversed(run.processes):
            with contextlib.suppress(Exception):process.stop()
        for client in clients:
            with contextlib.suppress(Exception):client.stop()
        cleanup=all(p.p.poll() is not None for p in run.processes)
        # Also stop partially initialized nodes whose setup/launch failed before
        # they could be appended to the ordinary ready-node list.
        candidates=list(source.glob('a*/agent.json'))+list(root.glob('*/agent-*/config.json'))
        for config_path in candidates:
            with contextlib.suppress(Exception):run.cli(run.agent,'stop-runtime',config_path)
        for node in run.agents:
            with socket.socket(socket.AF_UNIX) as s:
                try:s.connect(str(run.physical(node['cfg']['state_dir'])/'runtime/api/m.sock'))
                except (FileNotFoundError,ConnectionRefusedError):pass
                else:cleanup=False
        for server in (target,echo,getattr(run,'reality',None)):
            if server:server.shutdown();server.server_close()
        secrets_values=run.passwords+run.urls+[u.rsplit('/',1)[-1] for u in run.urls]+list(getattr(getattr(run,'http',None),'secrets',[]));patterns=[]
        for path in root.rglob('management-identity.json'):
            with contextlib.suppress(Exception):secrets_values.append(json.loads(path.read_text())['key_der'])
        for path in root.rglob('material.json'):
            with contextlib.suppress(Exception):secrets_values.append(json.loads(path.read_text())['private'])
        for value in secrets_values:
            if value:
                b=value.encode();patterns.extend((b,base64.b64encode(b),b.hex().encode()))
        for pth in [key,*root.rglob('checkpoint.key'),*root.rglob('api.key'),*root.rglob('master.key')]:
            if pth.exists():
                b=pth.read_bytes();patterns.extend((b,base64.b64encode(b),b.hex().encode()))
        logs=list(root.rglob('*.log'))+list(root.rglob('*.trace'));findings=[str(p.relative_to(root)) for p in logs if any(pattern in p.read_bytes() for pattern in patterns)]
        if findings or not cleanup:result='fail'
        record=dict(result=result,failure=failure,platform=a.platform,checks=records,timings_seconds=timing,elapsed_seconds=round(time.monotonic()-begin,3),snapshot_a=a_meta if 'a_meta' in locals() else None,snapshot_b=b_meta if 'b_meta' in locals() else None,restore_b=b_restore if 'b_restore' in locals() else None,release_sha256=sha(PACKAGE/'SHA256SUMS'),tool_sha256=sha(TOOL),os_release=(a.rootfs/'etc/os-release').read_text(),kernel=os.uname().release,mode='own fresh distro root; isolated mount/PID/network; actual Controller/Agent/recovery CLIs chroot; shared host kernel; controlled TCP, client TUN off',log_scan=dict(files=len(logs),patterns=len(patterns),findings=findings),all_owned_product_processes_stopped=cleanup)
        lib.write(root/'result.json',record);print(json.dumps(dict(result=result,platform=a.platform,checks=len(records),output=str(root/'result.json'))),flush=True)
    return 0 if result=='pass' else 1
if __name__=='__main__':raise SystemExit(main())
