#!/usr/bin/env python3
"""Single bounded cross-host R01 case; ordinary fixed CLIs, no SQL or product edits."""
import argparse, base64, contextlib, datetime as dt, hashlib, json, os, pathlib
import importlib.util, re, select, subprocess, sys, time, traceback
from preflight import ROOT, COMMIT, SSH, IPS, ssh, write
sys.path.append(str(ROOT/'scripts/integration/t03'))
spec=importlib.util.spec_from_file_location('t03_base_run',pathlib.Path(__file__).with_name('base.py'))
base=importlib.util.module_from_spec(spec);spec.loader.exec_module(base)
BaseRun,lib=base.Run,base.lib
sys.modules['run']=base
from transport import Worker as BaseWorker
from restart import immutable_task

def same_delete_intent(before,after):
    # A worker may first assign cleanup_task_id after the offline Agent returns.
    # Original installation tasks/operation order stay fixed; assigned cleanup
    # tasks must stay fixed once present. No request/key is replaced.
    assert len(before)==len(after)
    for old,new in zip(before,after):
        assert old.get('task_id')==new.get('task_id')
        if old.get('cleanup_task_id'):assert old['cleanup_task_id']==new.get('cleanup_task_id')
    return True

class Worker(BaseWorker):
    def __init__(self, index, local, remote):
        self.index=index; self.local=local; self.remote=pathlib.Path(remote); self.seq=0
        source=(ROOT/'scripts/integration/t03/worker.py').read_text()
        prefix, loop=source.rsplit('try:\n for line in sys.stdin:',1)
        source=prefix+(pathlib.Path(__file__).with_name('remote.py')).read_text()+'\ntry:\n for line in sys.stdin:'+loop
        for data, name in [(source.encode(),'worker.py'), ((ROOT/'scripts/integration/i03c/local.py').read_bytes(),'helpers/i03c/local.py')]:
            p=ssh(index,'umask 077; mkdir -p '+str(self.remote/name).rsplit('/',1)[0]+' && cat > '+remote+'/'+name,data)
            assert p.returncode==0, 'worker upload'
        self.log=open(local/('worker-ssh-%d.log'%index),'ab',buffering=0)
        command='MESHSTRATA_PRODUCT_COMMIT='+COMMIT+' PYTHONDONTWRITEBYTECODE=1 python3 '+remote+'/worker.py '+remote
        self.p=subprocess.Popen(SSH+['root@'+IPS[index],command],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=self.log)
        self.fixture_state={}
    def call(self,op,**kwargs):
        result=super().call(op,**kwargs)
        if op=='aux':self.fixture_state={kind:'started_unverified' for kind in ('http','socks5')}
        if op=='proxy-stop':self.fixture_state[kwargs['kind']]='stopped'
        if op=='proxy-resume':self.fixture_state[kwargs['kind']]='restored_unverified'
        if op=='fixture-proof':self.fixture_state[kwargs['kind']]='ready'
        return result

class Trace:
    def __init__(self, http, run): self.http=http; self.run=run; self.seen={}
    def __getattr__(self, key): return getattr(self.http,key)
    def __setattr__(self,key,value):
        if key=='csrf': self.http.csrf=value
        else: object.__setattr__(self,key,value)
    def raw(self, method, path, data=None, *args, **kwargs):
        started=lib.stamp()
        if path.startswith('/api/v1/'):
            attempt=dict(started=started,method=method,path=path,request_binding={k:data[k] for k in ('expected_revision','pin') if isinstance(data,dict) and k in data})
            self.run.request_starts.append(attempt);write(self.run.root/'request-starts.json',self.run.request_starts)
            write(self.run.root/'last-request-start.json',attempt)
            private_requests=self.run.root/'http-private-requests';private_requests.mkdir(mode=0o700,exist_ok=True)
            write(private_requests/('%06d.json'%len(self.run.request_starts)),dict(started=started,method=method,path=path,body=data))
        expected=args[0] if args else kwargs.get('status',(200,))
        call_kwargs=dict(kwargs);call_args=args
        if args:call_args=(tuple(range(100,600)),*args[1:])
        else:call_kwargs['status']=tuple(range(100,600))
        result=self.http.raw(method,path,data,*call_args,**call_kwargs)
        received_at=lib.stamp();self.run.last_http_response_at=received_at;self.run.last_http_response_monotonic=time.monotonic()
        import http.cookies
        for header in result[1].get_all('Set-Cookie',[]):
            cookies=http.cookies.SimpleCookie();cookies.load(header)
            self.run.passwords.extend(cookie.value for cookie in cookies.values() if cookie.value)

        if path.startswith('/api/v1/'):
            raw,_,status=result
            private_responses=self.run.root/'http-private-responses';private_responses.mkdir(mode=0o700,exist_ok=True)
            write(private_responses/('%06d.json'%len(self.run.request_starts)),dict(received_at=received_at,method=method,path=path,status=status,headers=list(result[1].items()),body_base64=base64.b64encode(raw).decode()))
            try: value=json.loads(raw) if raw else None
            except ValueError: value=None
            # Raw API DTOs stay private. No body/URL/config in console or public report.
            if not path.endswith('/download-link'):
                key=(method,path,status); digest=hashlib.sha256(raw).hexdigest()
                if method!='GET' or self.seen.get(key)!=digest:
                    self.seen[key]=digest; self.run.trace.append(dict(started=started,ended=lib.stamp(),response_received_at=received_at,method=method,path=path,status=status,value=value,request_binding={k:data[k] for k in ('expected_revision','pin') if isinstance(data,dict) and k in data}))
                    write(self.run.root/'api-timeline.json',self.run.trace)
        assert result[2] in expected,'HTTP status %d outside explicit expected statuses %s'%(result[2],expected)
        return result
    def api(self, method, path, data=None, status=(200,202), **kwargs):
        raw,_,_=self.raw(method,path,data,status,**kwargs); return json.loads(raw) if raw else None

class Run(BaseRun):
    def __init__(self,*args):
        super().__init__(*args); self.trace=[]; self.request_starts=[]; self.checks=[]; self.targets=[]; self.subscriptions={}; self.routes={}; self.phase_started=time.monotonic()
    def fixture_gate(self,label,hosts=None):
        rows=[]
        for i in sorted(set(range(2) if hosts is None else hosts)):
            worker=self.workers[i]
            for kind in ('http','socks5'):
                assert worker.fixture_state.get(kind)!='stopped','dependent phase requires restored fixture'
                rows.append(dict(host='AB'[i],state_before=worker.fixture_state.get(kind),proof=worker.call('fixture-proof',kind=kind)))
        write(self.root/('fixture-'+label+'.json'),dict(checked_at=lib.stamp(),rows=rows))
    def materials(self):
        super().materials();self.fixture_gate('initial')
    def remote_file(self,i,path,data):
        if isinstance(data,dict) and 'log_level' in data: data=dict(data,log_level='info')
        return super().remote_file(i,path,data)
    def login(self):
        if not isinstance(self.http,Trace): self.http=Trace(self.http,self)
        super().login()
        self.passwords.append(self.http.csrf)
        self.passwords.extend(cookie.value for cookie in self.http.jar if cookie.value)
        write(self.root/'generated-session-secrets.json',self.passwords)
        if not isinstance(self.http,Trace): self.http=Trace(self.http,self)
    def check(self,name,fn,bound=None):
        item=dict(id=name,started=lib.stamp(),result='running'); self.checks.append(item); write(self.root/'checks.json',self.checks)
        start=time.monotonic()
        try:
            out=fn(); item['result']='pass'; return out
        except Exception:
            item['result']='fail'; raise
        finally:
            item.update(ended=lib.stamp(),elapsed_seconds=round(time.monotonic()-start,3))
            if bound: item['bound_seconds']=bound
            write(self.root/'checks.json',self.checks)
    def node(self,hi,protocols=('ss2022','trojan','vless','hysteria2'),extra=False):
        if self.layout=='sharing' and extra:protocols=('ss2022',)
        return super().node(hi,protocols,extra)
    def observe_node(self,key,hi):
        return self.check('cold-current-inventory-'+str(hi),lambda:super(Run,self).observe_node(key,hi),55)
    def subscribe(self,route,profile,expiry=1200):
        out=self.check('prepared-confirmed-subscription',lambda:super(Run,self).subscribe(route,profile,expiry),90)
        self.subscriptions[out[0]['id']]=out[0]; return out
    def route(self,*args,**kwargs):
        self.fixture_gate('before-route-'+str(len(self.routes)))
        out=super().route(*args,**kwargs); self.routes[out['id']]=out; return out
    def cleanup_subscription(self,v):
        return self.check('delete-cleanup-'+v['id'],lambda:super(Run,self).cleanup_subscription(v),90)
    def pins_proof(self,node,pins,label):
        proof=self.workers[node['host']].call('runtime-proof',state=str(node['path'].parent/'s'),pins=[p['id'] for p in pins])
        write(self.root/(label+'.json'),proof);return proof
    def capture(self):
        # One snapshot only on failure. Never repeat a failed dependent branch.
        task_ids=set()
        for event in list(self.trace):
            value=event.get('value')
            if isinstance(value,dict):
                if event['path']=='/api/v1/subscriptions' and value.get('id'): self.subscriptions.setdefault(value['id'],value)
                if value.get('task_id'): task_ids.add(value['task_id'])
                for op in value.get('operations',[]):
                    for field in ('task_id','cleanup_task_id'):
                        if op.get(field): task_ids.add(op[field])
        for key in task_ids:
            with contextlib.suppress(Exception):write(self.root/('task-final-'+key+'.json'),self.http.api('GET','/api/v1/tasks/'+key))
        for node in self.agents:
            with contextlib.suppress(Exception):write(self.root/('preparation-final-'+node['id']+'.json'),self.http.api('GET','/api/v1/nodes/'+node['id']+'/preparation'))
        for key in self.targets:
            with contextlib.suppress(Exception):write(self.root/('target-final-'+key+'.json'),self.http.api('GET','/api/v1/egress-targets/'+key))
        for key in self.subscriptions:
            with contextlib.suppress(Exception):write(self.root/('subscription-final-'+key+'.json'),self.http.api('GET','/api/v1/subscriptions/'+key))
        for worker in self.workers:
            with contextlib.suppress(Exception):write(self.root/('snapshot-final-'+str(worker.index)+'.json'),worker.call('snapshot'))
    def final_state(self,label):
        record=dict(started=lib.stamp(),routes={},route_history={},subscriptions={},tasks={},runtime={})
        def get(path):
            try:return self.http.api('GET',path)
            except Exception as exc:return dict(evidence_error=type(exc).__name__)
        for key in self.routes:
            record['routes'][key]=get('/api/v1/routes/'+key)
            record['route_history'][key]=get('/api/v1/routes/'+key+'/history')
        for key in self.subscriptions:record['subscriptions'][key]=get('/api/v1/subscriptions/'+key)
        task_ids=set()
        for value in record['subscriptions'].values():
            for op in value.get('operations',[]):
                task_ids.update(op[k] for k in ('task_id','cleanup_task_id') if op.get(k))
        for value in record['route_history'].values():
            for publication in value.get('items',[]):
                if publication.get('task_id'):task_ids.add(publication['task_id'])
        for key in task_ids:record['tasks'][key]=get('/api/v1/tasks/'+key)
        for node in self.agents:
            try:record['runtime'][node['id']]=self.workers[node['host']].call('runtime-proof',state=str(node['path'].parent/'s'),pins=[])
            except Exception as exc:record['runtime'][node['id']]=dict(evidence_error=type(exc).__name__)
        record['ended']=lib.stamp();write(self.root/('final-state-'+label+'.json'),record)
        if label=='before-archive':
            assert all(v.get('revoked_at') and all(o['cleanup']=='confirmed' for o in v['operations']) for v in record['subscriptions'].values())
    def archive(self,route):
        super().archive(route)
        self.last_archive_monotonic=self.last_http_response_monotonic;self.last_archive_at=self.last_http_response_at
    def kernel_identities(self,label):
        rows={}
        for n in self.agents:
            proof=self.pins_proof(n,[],label+'-'+n['id']);active=proof['active'];assert len(active)==1
            p=active[0];assert p['pid']==p['api_peer_pid'];rows[n['id']]={k:p[k] for k in ('pid','start','api_peer_pid')}
        write(self.root/(label+'-identities.json'),rows);return rows
    def ports(self,node):
        return sorted({p for x in node['sockets'] for p in range(x['pool_first'],x['pool_last']+1)})
    def release_all(self,nodes,before):
        start=self.last_archive_monotonic;deadline=start+90;rows=[]
        write(self.root/'release-timeline.json',dict(last_archive_at=self.last_archive_at,bound_seconds=90,results=rows))
        try:
            for n in nodes:
                begun=lib.stamp();self.check('final-port-rebind-'+n['id'],lambda n=n:lib.wait_for(lambda:self.workers[n['host']].call('check-free',ports=self.ports(n)),max(0,deadline-time.monotonic())),90)
                rows.append(dict(node=n['id'],host='AB'[n['host']],ports=self.ports(n),started=begun,rebound_at=lib.stamp(),since_last_archive_seconds=round(time.monotonic()-start,6)))
                write(self.root/'release-timeline.json',dict(last_archive_at=self.last_archive_at,bound_seconds=90,results=rows))
            assert time.monotonic()<=deadline
            after=self.kernel_identities('after-rebind');assert before==after,'kernel changed during product cleanup'
            self.record('all_three_node_pools_actual_rebind_with_same_kernel_pid_start')
        finally:
            write(self.root/'release-timeline.json',dict(last_archive_at=self.last_archive_at,first_rebind_started=rows[0]['started'] if rows else None,ended=lib.stamp(),elapsed_seconds=round(time.monotonic()-start,6),bound_seconds=90,results=rows))
    def restart_retired(self,nodes):
        histories={k:self.http.api('GET','/api/v1/routes/'+k+'/history') for k in self.routes}
        for n in reversed(nodes):
            n['process'].stop();n['process']=self.launch(self.agent,n['path'],'retired-restart-'+n['id'])
            lib.wait_for(lambda n=n:self.http.api('GET','/api/v1/nodes/'+n['id'])['control']=='online',40)
            proof=self.pins_proof(n,[],'retired-restart-'+n['id']);pids={p['pid'] for p in proof['active']};assert pids
            for p in proof['owned_socket_snapshot']['managed_processes']:
                if p['pid'] in pids:assert not any(int(x['local'].split(':')[1],16) in self.ports(n) and (x['state']=='0A' or x['transport'].startswith('udp')) for x in p['sockets'])
            assert self.workers[n['host']].call('check-free',ports=self.ports(n))
        assert histories=={k:self.http.api('GET','/api/v1/routes/'+k+'/history') for k in self.routes}
        self.final_state('after-retired-restart');self.record('ordinary_agent_restart_same_checkpoint_no_port_resurrection_history_immutable')
    def target(self,node,kind,negative=False):
        worker=self.workers[node['host']]
        spec=dict(node_id=node['id'],type=kind,interface='',host='127.0.0.1',dial_ip='127.0.0.1',port=18081 if kind=='http' else 18082)
        pin=self.http.api('POST','/api/v1/egress-targets',dict(expected_revision=0,idempotency_key=lib.ident('target'),name='R04 '+kind,target=spec))['pin'];self.targets.append(pin['id'])
        def auth(password):
            return self.http.api('POST','/api/v1/egress-targets/'+pin['id']+'/credentials',dict(expected_revision=pin['revision'],idempotency_key=lib.ident('auth'),pin=pin,username='t03',password=password))['pin']
        if negative:
            password='intentional-invalid-'+self.aux_auth;self.passwords.append(password);pin=auth(password)
            rejected=worker.call('proxy-stats')[kind]['rejected']; deadline=self.validate_target(pin)
            lib.wait_for(lambda:worker.call('proxy-stats')[kind]['rejected']>rejected,max(0,min(10,deadline-time.monotonic())))
            detail=self.http.api('GET','/api/v1/egress-targets/'+pin['id']);assert detail['verification']!='verified' and not detail.get('observation',{}).get('current')
            self.record(kind+'_wrong_auth_rejected_no_current')
        pin=auth(self.aux_auth);before=worker.call('proxy-stats')[kind];start=time.monotonic();deadline=self.validate_target(pin)
        def current():
            detail=self.http.api('GET','/api/v1/egress-targets/'+pin['id']);return detail if detail.get('observation',{}).get('current') else None
        detail=lib.wait_for(current,max(0,deadline-time.monotonic()));elapsed=time.monotonic()-start;assert elapsed<=30
        after=worker.call('proxy-stats')[kind];assert after['accepted']>before['accepted'] and after['rejected']>before['rejected']
        assert detail['pin']==pin and detail['observation']['target']==pin and detail['observation']['business_udp']=='not_checked'
        write(self.root/(kind+'-current.json'),dict(elapsed_seconds=elapsed,bound_seconds=30,detail=detail,before=before,after=after,canary=worker.call('canary',echo=self.echo)))
        self.record(kind+'_exact_pin_current_independent_echo_negative_auth'); return pin
    def policy(self,node,target):
        return self.http.api('POST','/api/v1/egress-policies',dict(expected_revision=0,idempotency_key=lib.ident('policy'),name='R04 fixed',node_id=node['id'],dns=node['dns']['pin'],targets=[target],rules=[dict(destination='MATCH',target=target,no_resolve=False)]))['pin']
    def egress(self,node,profile,kind,negative=False,retain=False):
        pin=self.check(kind+'-observation',lambda:self.target(node,kind,negative),30 if not negative else None)
        policy=self.policy(node,pin);route=self.route([node],policy=policy);v,_,cfg=self.subscribe(route,profile);client,request=self.client(cfg);request()
        self.pins_proof(node,[policy],kind+'-active-runtime');self.record(kind+'_actual_forward')
        if not retain:
            self.workers[node['host']].call('proxy-stop',kind=kind);lib.wait_for(lambda:self.denied(request),12)
            assert self.workers[node['host']].call('canary',echo=self.echo)['independent_http'];self.record(kind+'_stopped_exit_refused_canary_alive')
            client.stop();self.cleanup_subscription(v);self.archive(route)
            lib.wait_for(lambda:self.workers[node['host']].call('check-free',ports=[cfg['proxies'][0]['port']]),90)
        return dict(pin=pin,policy=policy,route=route,subscription=v,config=cfg,client=client,request=request)

def observe(run,node,profile):
    # A real bad credential exercises failure isolation; no fake observation/SQL.
    run.check('failure-and-new-pin-recovery',lambda:run.target(node,'socks5',True))
    before=lib.wait_for(lambda:run.current_observation(node['id']),55)['observation']
    def refreshed():
        value=run.current_observation(node['id']);return value and value['observation']!=before
    lib.wait_for(refreshed,55)
    run.record('background_inventory_refresh_after_admin_validate_failure')
    reconnect_before=run.current_observation(node['id'])['observation']
    write(run.root/'reconnect-before.json',reconnect_before)
    node['process'].stop();node['process']=run.launch(run.agent,node['path'],'agent-reconnect')
    lib.wait_for(lambda:run.current_observation(node['id']) and run.http.api('GET','/api/v1/nodes/'+node['id'])['control']=='online' and run.current_observation(node['id'])['observation'].get('observed_at')!=reconnect_before.get('observed_at'),55)
    write(run.root/'reconnect-after.json',run.current_observation(node['id'])['observation'])
    run.record('normal_agent_reconnect_fresh_observed_at_current_inventory_recovered')

def sequence(run,node,profile):
    first=run.egress(node,profile,'http')
    before=run.http.api('GET','/api/v1/routes/'+first['route']['id'])
    second=run.egress(node,profile,'socks5',True,retain=True)
    proof=run.pins_proof(node,[first['pin'],second['pin']],'sequence-candidate-pins')
    assert len(proof['active'])==1
    names=proof['active'][0]['live_egress_names']
    assert any(second['pin']['id'] in name for name in names) and not any(first['pin']['id'] in name for name in names)
    run.http.api('GET','/api/v1/egress-policies/'+first['policy']['id'])
    after=run.http.api('GET','/api/v1/routes/'+first['route']['id']);assert before==after
    write(run.root/'old-route-history-unchanged.json',dict(before=before,after=after))
    run.record('old_archived_route_history_unchanged_new_socks_task_confirmed')
    run.workers[node['host']].call('proxy-stop',kind='socks5');lib.wait_for(lambda:run.denied(second['request']),12)
    assert run.workers[node['host']].call('canary',echo=run.echo)['independent_http'];run.record('socks5_stopped_exit_refused_canary_alive')
    second['client'].stop();run.cleanup_subscription(second['subscription']);run.archive(second['route'])

def restart(run,node,profile):
    route=run.route([node]);v,_,cfg=run.subscribe(route,profile);client,request=run.client(cfg)
    keys=[o['task_id'] for o in v['operations'] if o.get('task_id')];assert keys and all(o['state']=='confirmed' for o in v['operations'])
    before={k:immutable_task(run.http.api('GET','/api/v1/tasks/'+k)) for k in keys};write(run.root/'immutable-task-before.json',before)
    worker=run.workers[run.client_host];worker.call('stream-open',key=client.key,stream='retained');assert worker.call('stream-request',stream='retained')
    run.cp.stop();run.cp=run.launch(run.controller,run.ccfg,'controller-restart');lib.wait_for(lambda:run.http.api('GET','/readyz'));run.login()
    node['process'].stop();node['process']=run.launch(run.agent,node['path'],'agent-restart');lib.wait_for(lambda:run.http.api('GET','/api/v1/nodes/'+node['id'])['control']=='online',40)
    request();assert worker.call('stream-request',stream='retained')
    after={k:immutable_task(run.http.api('GET','/api/v1/tasks/'+k)) for k in keys};assert before==after;write(run.root/'immutable-task-after.json',after)
    run.record('exact_original_task_artifact_confirmed_retained_and_new_tcp_after_both_restarts')
    worker.call('stream-close',stream='retained');client.stop();run.cleanup_subscription(v);run.archive(route)
    lib.wait_for(lambda:run.workers[node['host']].call('check-free',ports=[cfg['proxies'][0]['port']]),90)
    run.record('cleanup_port_rebind_confirmed')

def wrongpin(run,cfg,request):
    bad=json.loads(json.dumps(cfg));proxy=bad['proxies'][0]
    if 'fingerprint' in proxy:proxy['fingerprint']='0'*64
    elif 'reality-opts' in proxy:proxy['reality-opts']['public-key']=base64.urlsafe_b64encode(os.urandom(32)).decode().rstrip('=')
    else:
        # Mihomo TLS leaf pin uses fingerprint for the generated TLS protocols.
        proxy['fingerprint']='0'*64
    worker=run.workers[run.client_host];key=lib.ident('wrongpin');node=run.current_ingress
    result=worker.call('client',key=key,config=bad,hosts={'test.local':IPS[node['host']]},ca=(run.root/'controller-keys/web-ca.pem').read_text())
    try:assert not worker.call('request',key=key),'wrong business pin forwarded'
    finally:worker.call('stop',pid=result['pid'])
    request();run.record('wrong_business_pin_rejected_correct_client_retained')

def history(run,node,profile,prefix_only=False):
    # Original all: keep the four published routes (delete only subscriptions),
    # keep two/three-hop subscriptions and both proxy-exit subscriptions alive.
    run.client_host=0
    write(run.root/'client-placement.json',dict(controller='AB'[run.ci],client='AB'[run.client_host],reason='Ubuntu clients to control Alpine memory'))
    write(run.root/'topology.json',dict(controller='AB'[run.ci],firstNode='AB'[node['host']],otherOrdinaryNode='AB'[run.ci],extraNode='A',client='A',ordinaryTCP=list(range(28443,28446 if run.layout=='original' else 28448)),ordinaryHy2UDP=28446,extraTCP=list(range(29443 if run.layout=='original' else 29444,29446)),extraHy2UDP=list(range(29443,29446)) if run.layout=='original' else [29443]))
    other=run.node(run.ci);extra=run.node(0,extra=True)
    nodes=[node,other,extra] if node['host']==1 else [node,other,extra]
    for idx,protocol in enumerate(('ss2022','trojan','vless','hysteria2')):
        def entry():
            route=run.route([node],idx);v,_,cfg=run.subscribe(route,profile);client,request=run.client(cfg)
            if idx in (1,2,3):wrongpin(run,cfg,request)
            client.stop();run.cleanup_subscription(v);run.record('history_entry_'+protocol);return route
        alternate=run.check('history-entry-'+protocol,entry)
    for indices in ([0,1],[1,2,3]):
        route=run.route(nodes[:len(indices)],indices);v,_,cfg=run.subscribe(route,profile);client,request=run.client(cfg)
        worker=run.workers[run.client_host];stream='path-'+str(len(indices));worker.call('stream-open',key=client.key,stream=stream);assert worker.call('stream-request',stream=stream)
        for w in run.workers:write(run.root/('path-'+str(len(indices))+'-'+str(w.index)+'.json'),w.call('snapshot'))
        worker.call('stream-close',stream=stream);run.record('history_mixed_'+str(len(indices))+'_actual_tcp')
    retained_egress=[run.egress(nodes[-1],profile,'http',retain=True),run.egress(nodes[-1],profile,'socks5',retain=True)]
    # Remote lifecycle additionally tests provider refresh, retained stream and
    # Agent restart, while preserving the original all ordering to offline expiry.
    if prefix_only:
        for w in run.workers:write(run.root/('original-prefix-sockets-'+str(w.index)+'.json'),w.call('snapshot'))
        for n in nodes:run.pins_proof(n,[],'original-prefix-runtime-'+n['id'])
        run.record('original_r09_http_tcp29443_hy2_udp29443_prefix_complete')
    else:
        run.fixture_gate('before-lifecycle')
        run.check('history-lifecycle-through-offline-expiry-delete',lambda:run.lifecycle(route,alternate,profile))
    for kind,egress in zip(('http','socks5'),retained_egress):
        egress['request']();run.workers[nodes[-1]['host']].call('proxy-stop',kind=kind)
        lib.wait_for(lambda:run.denied(egress['request']),12)
        assert run.workers[nodes[-1]['host']].call('canary',echo=run.echo)['independent_http']
        run.record(kind+'_selected_exit_stopped_no_direct_fallback_independent_canary_live')
        run.workers[nodes[-1]['host']].call('proxy-resume',kind=kind)
        proof=run.workers[nodes[-1]['host']].call('fixture-proof',kind=kind)
        lib.wait_for(egress['request'],24)
        write(run.root/('fixture-restored-'+kind+'.json'),dict(restored_at=lib.stamp(),proof=proof,downloaded_client_forwarded=True))
        run.record(kind+'_same_test_exit_restored_actual_forward_before_cleanup')
        egress['client'].stop()
    # Every identity must actually be revoked and cleanup confirmed, including
    # identities already revoked by lifecycle. GET never creates a new delete key.
    run.fixture_gate('before-concentrated-cleanup')
    for v in list(run.subscriptions.values()):run.cleanup_subscription(v)
    run.final_state('before-archive')
    before=run.kernel_identities('before-last-archive')
    for route in reversed(list(run.routes.values())):run.archive(route)
    run.release_all(nodes,before)
    run.final_state('after-wait')
    run.record('history_all_last_references_real_port_release')
    run.restart_retired(nodes)

def sharing(run,node,profile):
    run.client_host=0
    middle=node if node['host']==1 else run.node(1)
    terminal=node if node['host']==0 else run.node(0)
    entry=run.node(0,extra=True);nodes=[entry,middle,terminal]
    write(run.root/'topology.json',dict(controller='AB'[run.ci],client='A',order=[dict(role=role,node=n['id'],host='AB'[n['host']]) for role,n in zip(('entry','middle','terminal'),nodes)]))
    def proof(label):
        snapshots={w.index:w.call('snapshot') for w in run.workers}
        for i,value in snapshots.items():write(run.root/(label+'-'+str(i)+'.json'),value)
        ports=[]
        for n in [middle,terminal]:
            prefix=str(n['path'].parent/'s')+'/'
            processes=[p for p in snapshots[n['host']]['managed_processes'] if any(a.startswith(prefix) for a in p['argv'])]
            assert len(processes)==1
            ports.append(sorted({int(x['local'].split(':')[1],16) for x in processes[0]['sockets'] if x['state']=='0A' and x['transport'].startswith('tcp')}))
        return ports
    route=run.route(nodes,[0,1,0]);a,_,ca=run.subscribe(route,profile);pa,ra=run.client(ca);b,_,cb=run.subscribe(route,profile);pb,rb=run.client(cb)
    assert ca['proxies'][0]['password']!=cb['proxies'][0]['password'] and ca['proxies'][0]['port']!=cb['proxies'][0]['port']
    worker=run.workers[run.client_host]
    for name,p in [('a',pa),('b',pb)]:worker.call('stream-open',key=p.key,stream=name);assert worker.call('stream-request',stream=name)
    old=proof('shared');assert all(len(p)==1 for p in old);run.record('same_suffix_shared_one_internal_listener')
    run.cp.stop();run.cp=run.launch(run.controller,run.ccfg,'sharing-controller-restart');lib.wait_for(lambda:run.http.api('GET','/readyz'));run.login();run.replay_publications();assert worker.call('stream-request',stream='a') and worker.call('stream-request',stream='b')
    policy=run.route_policies[route['id']];view=run.http.api('GET','/api/v1/egress-policies/'+policy['id'])
    new=run.http.api('PATCH','/api/v1/egress-policies/'+policy['id'],dict(expected_revision=policy['revision'],idempotency_key=lib.ident('revision'),name='R04 next policy',node_id=view['node_id'],dns=view['dns'],targets=view['targets'],rules=view['rules']))['pin']
    assert new['revision']>policy['revision'];run.edit_next_route=True;alternate=run.route(nodes,[0,1,0],policy=new);c,_,cc=run.subscribe(alternate,profile);pc,rc=run.client(cc)
    forked=proof('forked');assert all(set(a)<set(b) and len(b)==2 for a,b in zip(old,forked))
    run.pins_proof(terminal,[policy,new],'active-two-policy-pins');run.record('distinct_exact_policy_pin_distinct_internal_listeners')
    worker.call('stream-open',key=pc.key,stream='c');assert worker.call('stream-request',stream='c')
    offline=entry if run.ci==0 else middle
    if run.ci==1:run.cleanup_subscription(c)
    before_offline=run.kernel_identities('before-offline-new-pin')
    offline['process'].stop();start=time.monotonic();deadline=start+90
    timeline=dict(offline_node=offline['id'],offline_host='AB'[offline['host']],mode='entry_delete_unconfirmed' if run.ci==0 else 'middle_sender_unconfirmed',started=lib.stamp(),bound_seconds=90)
    write(run.root/'offline-new-pin.json',timeline)
    if run.ci==0:
        current=run.http.api('GET','/api/v1/subscriptions/'+c['id']);assert not current.get('revoked_at')
        delete=dict(expected_revision=current['revision'],idempotency_key=lib.ident('offline-cleanup'))
        if not hasattr(run,'delete_requests'):run.delete_requests={}
        assert c['id'] not in run.delete_requests;run.delete_requests[c['id']]=delete
        deleted=run.http.api('DELETE','/api/v1/subscriptions/'+c['id'],delete)
        write(run.root/'offline-original-delete.json',dict(before=current,response=deleted,request=delete))
        run.fetch(run.downloads[c['id']],(404,))
    if run.ci==1:run.archive(alternate);timeline['archive_ended']=lib.stamp()
    # Short real offline window; no kernel stop, state injection or enlarged budget.
    until=time.monotonic()+2
    while time.monotonic()<until:time.sleep(.1)
    pending=run.http.api('GET','/api/v1/subscriptions/'+c['id'])
    timeline['subscription_operations']=[{k:o[k] for k in ('state','cleanup','task_id','cleanup_task_id') if k in o} for o in pending['operations']]
    if run.ci==0:
        assert pending.get('revoked_at') and any(o['cleanup']!='confirmed' for o in pending['operations'])
        write(run.root/'offline-pending-subscription.json',pending)
        current_route=run.http.api('GET','/api/v1/routes/'+alternate['id'])
        rejected=run.http.api('DELETE','/api/v1/routes/'+alternate['id'],dict(expected_revision=current_route['pin']['revision'],idempotency_key=lib.ident('expected-dependency-in-use')),status=(409,))
        assert rejected['error']['code']=='DEPENDENCY_IN_USE'
        timeline['expected_archive_409']=dict(code=rejected['error']['code'],recorded_at=lib.stamp())
    held=proof('offline-new-pin-held');assert held==forked,'downstream listener released while sender removal unconfirmed'
    assert run.kernel_identities('during-offline-new-pin')==before_offline,'Agent stop changed kernel'
    assert worker.call('stream-request',stream='a') and worker.call('stream-request',stream='b')
    timeline['held_ports']=held;timeline['held_confirmed_at']=lib.stamp();write(run.root/'offline-new-pin.json',timeline)
    offline['process']=run.launch(run.agent,offline['path'],'short-offline-recovery-'+offline['id'])
    lib.wait_for(lambda:run.http.api('GET','/api/v1/nodes/'+offline['id'])['control']=='online',min(40,max(0,deadline-time.monotonic())))
    if run.ci==0:
        def cleaned():
            value=run.http.api('GET','/api/v1/subscriptions/'+c['id']);return value if value.get('revoked_at') and all(o['cleanup']=='confirmed' for o in value['operations']) else None
        current=lib.wait_for(cleaned,max(0,deadline-time.monotonic()))
        timeline['entry_cleanup_confirmed_at']=lib.stamp()
        assert same_delete_intent(pending['operations'],current['operations'])
        replay=run.http.api('DELETE','/api/v1/subscriptions/'+c['id'],delete);assert run.http.api('GET','/api/v1/subscriptions/'+c['id'])['operations']==current['operations']
        write(run.root/'offline-restored-delete.json',dict(confirmed=current,replay=replay,original_task_identity_unchanged=True))
        run.fetch(run.downloads[c['id']],(404,));write(run.root/('cleanup-'+c['id']+'.json'),current)
        assert run.denied(rc) and not worker.call('stream-request',stream='c');pc.stop()
        run.archive(alternate);timeline['archive_ended']=lib.stamp()
    for n,old_ports,new_ports in zip([middle,terminal],old,forked):lib.wait_for(lambda n=n,old_ports=old_ports,new_ports=new_ports:run.workers[n['host']].call('check-free',ports=list(set(new_ports)-set(old_ports))),max(0,deadline-time.monotonic()))
    timeline.update(recovered_at=lib.stamp(),elapsed_seconds=round(time.monotonic()-start,6),result='pass');assert timeline['elapsed_seconds']<=90;write(run.root/'offline-new-pin.json',timeline)
    assert run.kernel_identities('after-offline-new-pin')==before_offline
    run.record('short_agent_offline_unconfirmed_sender_holds_downstream_kernel_live_then_normal_recovery_releases')
    assert worker.call('stream-request',stream='a') and worker.call('stream-request',stream='b');run.record('new_pin_cleanup_old_pin_streams_live')
    run.cleanup_subscription(a);assert not worker.call('stream-request',stream='a') and worker.call('stream-request',stream='b');assert proof('one-reference')==old;pa.stop()
    run.record('one_reference_removed_other_identity_stream_live')
    run.cleanup_subscription(b);assert not worker.call('stream-request',stream='b');pb.stop()
    run.final_state('before-archive');before=run.kernel_identities('before-last-archive');run.archive(route)
    run.release_all(nodes,before)
    run.record('last_reference_cleanup_real_port_release');run.restart_retired(nodes)
    write(run.root/'sharing-summary.json',dict(old_policy=policy,new_policy=new,shared_ports=old,forked_ports=forked))

def main():
    parser=argparse.ArgumentParser();parser.add_argument('private_root');parser.add_argument('--phase',required=True);parser.add_argument('--controller',required=True,type=int,choices=[0,1]);parser.add_argument('--layout',choices=['original','five-slot','sharing'],default='five-slot');parser.add_argument('--scenario',required=True,choices=['observe','correct-first','sequence','restart','history','history-prefix','sharing'])
    args=parser.parse_args();args.layout=('sharing' if args.scenario=='sharing' else args.layout) if args.scenario in ('history','history-prefix','sharing') else 'original';assert re.fullmatch(r'r[0-9]+-[a-z-]+',args.phase);os.umask(0o077)
    local=pathlib.Path(args.private_root).resolve();mapping=json.loads((local/'mapping.json').read_text());assert mapping['commit']==COMMIT
    folder=local/args.phase;folder.mkdir(mode=0o700);workers=[];run=None
    sources=list(pathlib.Path(__file__).parent.glob('*.py'))+list((ROOT/'scripts/integration/t03').glob('*.py'))+[ROOT/'scripts/integration/i03c/local.py']
    result=dict(product_commit=COMMIT,scenario=args.scenario,layout=args.layout,controller='AB'[args.controller],phase=args.phase,started=lib.stamp(),tool_sha256={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sources})
    write(folder/'result.json',result);source=folder/'source';source.mkdir(mode=0o700)
    for p in sources:write(source/(p.parent.name+'-'+p.name),p.read_bytes())
    try:
        for i in range(2):workers.append(Worker(i,folder,mapping['remote']))
        run=Run(folder,workers,args.controller,args.phase);run.layout=args.layout;run.start_controller();run.materials();node=run.node(1-args.controller);profile=run.profile()
        if args.scenario=='correct-first':run.egress(node,profile,'socks5')
        elif args.scenario=='history-prefix':history(run,node,profile,prefix_only=True)
        else:globals()[args.scenario](run,node,profile)
        result['result']='pass'
    except Exception as exc:
        write(folder/'error.txt',traceback.format_exc());result.update(result='fail',error_type=type(exc).__name__);print(args.phase,'failed; private diagnostics saved',flush=True)
    finally:
        if run:
            run.capture();result['checks']=run.checks
            generated=run.urls+run.passwords+[u.rsplit('/',1)[-1] for u in run.urls]
            for w in workers:
                with contextlib.suppress(Exception):result.setdefault('secret_log_findings',{})['AB'[w.index]]=w.call('scan',secrets=generated)
        for w in workers:
            try:result.setdefault('cleanup',{})['AB'[w.index]]=w.call('finish');w.close()
            except Exception:write(folder/('cleanup-error-'+str(w.index)+'.txt'),traceback.format_exc());result.setdefault('cleanup',{})['AB'[w.index]]=dict(failed=True)
        result['ended']=lib.stamp();write(folder/'result.json',result)
        print(json.dumps({k:v for k,v in result.items() if k not in ('tool_sha256','secret_log_findings','checks')}),flush=True)
        if result.get('result')!='pass':sys.exit(1)
if __name__=='__main__':main()
