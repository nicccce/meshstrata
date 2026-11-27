#!/usr/bin/env python3
"""One bounded continuation of outage-01; no recreated state or authorization.

The initial helper stopped normally after an unmet task-failure precondition.
This continuation therefore includes ordinary Controller/Agent recovery and
must NEVER be reported as an uninterrupted exit-only recovery measurement.
"""
import contextlib
import json
import os
from pathlib import Path
import threading
import time
import traceback
import base64

import local as d
import peer


def main(root):
    os.umask(0o077)
    root=root.resolve()
    assert root.is_relative_to(d.ROOT/'.local/d07')
    initial=json.loads((root/'result.json').read_text())
    assert initial['result']=='fail' and initial['tool_shutdown'].startswith('owned CLI')
    assert not (root/'continuation.json').exists()
    events=[json.loads(s) for s in (root/'http-private.jsonl').read_text().splitlines()]
    requests=[v for v in events if v['event']=='request']
    response_values=[]
    for v in events:
        if v['event']=='response':
            with contextlib.suppress(ValueError):response_values.append((v,json.loads(base64.b64decode(v['body_base64']))))
    creates=[v for e,v in response_values if e['method']=='POST' and e['path']=='/api/v1/subscriptions' and e['status']==202]
    assert len(creates)==2
    a,b=creates
    deletion=[r for r in requests if r['method']=='DELETE' and r['path']=='/api/v1/subscriptions/'+a['id']]
    assert len(deletion)==1
    body=deletion[0]['data']
    login=next(r['data'] for r in requests if r['path']=='/api/v1/auth/login')
    credential=next(r['data'] for r in requests if r['path'].endswith('/credentials'))
    target=next(r['data']['target'] for r in requests if r['method']=='POST' and r['path']=='/api/v1/egress-targets')
    cfg=json.loads((root/'controller.json').read_text())
    echo_address=cfg['secure']['egress_probes'][0].rsplit(':',1)
    run=d.Run(root,d.FIXED/'meshstrata-controller',d.FIXED/'meshstrata-agent',d.FIXED/'mihomo')
    run.result=dict(result='fail',chain='same outage state ordinary restart continuation',
                    exit_only_measurement=False,started=peer.stamp(),peers=[],intent_timeline=[],
                    original_subscription_id=a['id'],original_delete_key_sha256=peer.digest(body['idempotency_key'].encode()))
    run.save=lambda:d.lib.write(root/'continuation.json',run.result)
    run.password=login['password'];run.passwords.extend([login['password'],credential['password']])
    run.delete_start=time.monotonic()
    run.target=d.lib.http.server.ThreadingHTTPServer(('127.0.0.1',0),d.lib.Target)
    echo=d.lib.TCP((echo_address[0],int(echo_address[1])),d.fixed.LongEcho)
    run.echo=cfg['secure']['egress_probes'][0]
    proxy=d.lib.TCP(('127.0.0.1',target['port']),d.fixed.r03.counted(d.lib.HTTPProxy))
    proxy.username=credential['username'];proxy.password=credential['password']
    proxy.canary=run.echo;proxy.target_port=run.target.server_address[1]
    proxy.stats=dict(accepted=0,rejected=0);proxy.stats_lock=threading.Lock()
    run.proxies={'http':proxy}
    servers=[run.target,echo,proxy]
    for s in servers:threading.Thread(target=s.serve_forever,daemon=True).start()
    run.ccfg=root/'controller.json';run.origin=cfg['secure']['public_origin']
    run.node_origin=cfg['secure']['controller_url']
    d.CaptureHTTP.journal=root/'continuation-http-private.jsonl';d.lib.HTTP=d.CaptureHTTP
    run.http=d.CaptureHTTP(run.origin,root/'controller-keys/web-ca.pem')
    try:
        begun=time.monotonic()
        run.cp=run.launch(run.controller,run.ccfg,'continuation-controller')
        d.lib.wait_for(lambda:run.http.api('GET','/readyz'),20)
        run.login()
        path=root/'a0/agent.json';ncfg=json.loads(path.read_text())
        n=dict(id=ncfg['control']['node_id'],path=path,cfg=ncfg,sockets=ncfg['runtime']['provisioning']['sockets'])
        n['process']=run.launch(run.agent,path,'continuation-agent');run.agents.append(n)
        def done():
            current,tasks=run.poll_sub(a,'same-state-restored-with-normal-restart')
            return current if all(o['cleanup']=='confirmed' for o in current['operations']) else None
        complete=d.lib.wait_for(done,max(0,90-(time.monotonic()-begun)))
        run.result['recovery_seconds_with_ordinary_restarts']=round(time.monotonic()-begun,6)
        run.result['same_intent_confirmed']=True
        assert [o['task_id'] for o in complete['operations']]==[o['task_id'] for o in initial['intent_timeline'][-1]['subscription']['operations']]
        run.http.api('DELETE','/api/v1/subscriptions/'+a['id'],body)
        run.result['exact_original_delete_replay']=True
        current_b=run.http.api('GET','/api/v1/subscriptions/'+b['id'])
        assert not current_b['revoked_at']
        configs=[json.loads(p.read_text()) for p in root.glob('client_*/full-default-tun.json')]
        original_b=next(c for c in configs if c['proxies'][0]['port']==current_b['entries'][0]['port'])
        pb,rb=run.client(original_b);rb()
        # The revoked entry has no listener, independently of the restored exit.
        pa=initial['intent_timeline'][-1]['subscription']['entries'][0]['port']
        assert run.free_ports([pa])
        run.result['revoked_entry_port_rebound_while_other_identity_forwarded']=True
        run.peer(n,'continuation-recovered')
        pb.stop();run.delete(b)
        create_body=next(r['data'] for r in requests if r['method']=='POST' and r['path']=='/api/v1/subscriptions')
        route=run.http.api('GET','/api/v1/routes/'+create_body['routes'][0]['id'])
        run.archive(route['published'])
        d.lib.wait_for(lambda:run.free(n),90)
        run.result['product_cleanup']=dict(confirmed=True,pool_rebound=True,before_tool_stop=True)
        run.result['result']='pass_with_restart_qualification'
    except Exception as e:
        run.result['error_class']=type(e).__name__;d.lib.write(root/'continuation-exception-private.txt',traceback.format_exc())
    finally:
        run.save()
        try:
            run.close();assert all(p.p.poll() is not None for p in run.processes)
            run.result['tool_shutdown']='owned CLI/client exited and normal stop-runtime API sockets absent'
        except Exception:
            run.result['tool_shutdown']='failed';d.lib.write(root/'continuation-shutdown-private.txt',traceback.format_exc())
        for s in servers:s.shutdown();s.server_close()
        try:run.result['log_scan']=d.fixed.scan(run,root/'continuation-scan-patterns.json')
        except Exception:run.result['log_scan']=dict(result='failed')
        run.result['ended']=peer.stamp();run.save()
    print(json.dumps({k:v for k,v in run.result.items() if k not in ('peers','intent_timeline')}))


if __name__=='__main__':
    import sys
    main(Path(sys.argv[1]))
