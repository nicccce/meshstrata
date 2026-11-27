#!/usr/bin/env python3
"""Two bounded R06 diagnostics. Frozen helpers + fixed binaries; loopback only.

Run from repository root, with PYTHONDONTWRITEBYTECODE=1. All output is private.
Never imports mutable product code, never writes SQL, never retries a scenario.
"""
import argparse
import contextlib
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import threading
import time
import traceback

import peer

ROOT = Path(__file__).resolve().parents[3]
FIXED = ROOT/'.local/stage3-artifacts/e39ec2f4ca23a9d5f4a08aba421f34b18c93e4bd'
SOURCE = ROOT/'.local/d07/source'
spec = importlib.util.spec_from_file_location('fixed_r06', SOURCE/'scripts/integration/r06/local.py')
fixed = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixed)
lib = fixed.lib


class Owned(lib.Owned):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.argv_hash = peer.identity(self.p.pid).get('argv_sha256')

    def stop(self):
        if self.p.poll() is None:
            current = peer.identity(self.p.pid)
            assert current.get('start') == self.start and current.get('argv_sha256') == self.argv_hash, 'owned identity changed'
        super().stop()


lib.Owned = Owned
OriginalHTTP = lib.HTTP


class CaptureHTTP(OriginalHTTP):
    def raw(self, method, path, data=None, *args, **kwargs):
        begun = peer.stamp()
        # Includes cookies, full URL/body and credentials; private journal only.
        peer.persist(self.journal, dict(event='request', started=begun, method=method, path=path, data=data))
        value = super().raw(method, path, data, *args, **kwargs)
        peer.persist(self.journal, dict(event='response', started=begun, ended=peer.stamp(), method=method,
                                       path=path, status=value[2], body_base64=__import__('base64').b64encode(value[0]).decode()))
        return value


def safe_sub(v):
    return {k: v.get(k) for k in ('id', 'revision', 'revoked_at', 'sync', 'operations')} | {
        'entries': [{k: e.get(k) for k in ('id', 'identity_id', 'generation', 'port', 'revoked_at', 'cleanup', 'sync')} for e in v['entries']]}


class Run(fixed.Run):
    def peer(self, node, phase):
        state = Path(node['cfg']['state_dir'])
        expected = peer.owned_expected(state, self.mihomo)
        args = json.loads(next(state.rglob('kernel-process.json')).read_bytes())['Args']
        config = Path(args[args.index('-f')+1])
        row = peer.observe(state/'runtime/api/m.sock', expected, self.root/'peers.jsonl', phase,
                           binary=self.mihomo, state=state, config=config)
        self.result['peers'].append(peer.summary(row))
        self.save()
        assert row['accepted'], 'strict peer evidence rejected: '+','.join(row['codes'])
        return expected

    def save(self):
        lib.write(self.root/'result.json', self.result)

    def poll_sub(self, sub, label):
        v = self.http.api('GET', '/api/v1/subscriptions/'+sub['id'])
        tasks = {}
        for op in v['operations']:
            if op.get('cleanup_task_id'):
                tasks[op['cleanup_task_id']] = self.http.api('GET', '/api/v1/tasks/'+op['cleanup_task_id'])
        # Tasks are public DTOs; omit any incidental future fields by whitelist.
        safe_tasks = {k: {x: t.get(x) for x in ('id', 'revision', 'kind', 'subject', 'state', 'created_at', 'deadline', 'nodes')} for k,t in tasks.items()}
        row = dict(stage=label, at=peer.stamp(), since_delete=round(time.monotonic()-self.delete_start, 6),
                   subscription=safe_sub(v), tasks=safe_tasks)
        peer.persist(self.root/'intent.jsonl', row)
        self.result['intent_timeline'].append(row)
        self.save()
        return v, tasks

    def peer_chain(self):
        self.start_controller(); self.business_materials()
        n = self.node(('ss2022',)); profile = self.profile()
        route = self.route([n])
        a, _, ca = self.subscribe(route, profile)
        pa, ra = self.client(ca)
        first = self.peer(n, 'normal-start')
        b, _, cb = self.subscribe(route, profile)
        pb, rb = self.client(cb)
        second = self.peer(n, 'normal-reload')
        assert first['pid'] == second['pid'] and first['start'] == second['start']
        n['process'].stop()
        self.peer(n, 'agent-offline-kernel-retained')
        n['process'] = self.launch(self.agent, n['path'], 'ordinary-agent-recovery')
        lib.wait_for(lambda: self.http.api('GET', '/api/v1/nodes/'+n['id'])['control'] == 'online', 40)
        ra(); rb()
        self.peer(n, 'ordinary-agent-recovery')
        pa.stop(); pb.stop()
        self.delete(a); self.peer(n, 'one-identity-removed')
        self.delete(b); self.archive(route)
        lib.wait_for(lambda: self.free(n), 90)
        self.peer(n, 'product-cleanup-rebound')
        self.result['product_cleanup'] = dict(confirmed=True, pool_rebound=True, before_tool_stop=True)

    def outage_chain(self):
        self.start_controller(); self.business_materials()
        n = self.node(('ss2022',)); profile = self.profile()
        proxy = self.proxies['http']
        spec = dict(node_id=n['id'], type='http', interface='', host='127.0.0.1', dial_ip='127.0.0.1', port=proxy.server_address[1])
        pin = self.http.api('POST', '/api/v1/egress-targets', dict(expected_revision=0, idempotency_key=lib.ident('target'), name='D07 HTTP', target=spec))['pin']
        pin = self.http.api('POST', '/api/v1/egress-targets/'+pin['id']+'/credentials', dict(expected_revision=pin['revision'], idempotency_key=lib.ident('auth'), pin=pin, username=proxy.username, password=proxy.password))['pin']
        deadline = self.validate(pin)
        lib.wait_for(lambda: self.http.api('GET', '/api/v1/egress-targets/'+pin['id']).get('observation', {}).get('current'), max(0, deadline-time.monotonic()))
        policy = self.http.api('POST', '/api/v1/egress-policies', dict(expected_revision=0, idempotency_key=lib.ident('policy'), name='D07', node_id=n['id'], dns=n['dns']['pin'], targets=[pin], rules=[dict(destination='MATCH', target=pin, no_resolve=False)]))['pin']
        route = self.route([n], policy=policy)
        a, url, ca = self.subscribe(route, profile)
        b, _, cb = self.subscribe(route, profile)
        pa, ra = self.client(ca); pb, rb = self.client(cb)
        b_before = safe_sub(self.http.api('GET', '/api/v1/subscriptions/'+b['id']))
        self.peer(n, 'outage-before')
        address = proxy.server_address
        auth_binding = peer.digest(json.dumps([address, proxy.username, proxy.password]).encode())
        attrs = {k: getattr(proxy, k) for k in ('username', 'password', 'canary', 'target_port', 'stats', 'stats_lock')}
        proxy.shutdown(); proxy.server_close()
        self.result['exit_stopped'] = peer.stamp()
        lib.wait_for(lambda: self.denied(ra), 12)
        v = self.http.api('GET', '/api/v1/subscriptions/'+a['id'])
        body = dict(expected_revision=v['revision'], idempotency_key=lib.ident('delete'))
        self.delete_start = time.monotonic()
        self.result['delete_started'] = peer.stamp()
        self.http.api('DELETE', '/api/v1/subscriptions/'+a['id'], body)
        self.fetch(url, status=(404,))
        self.http.raw('POST', '/api/v1/subscriptions/'+a['id']+'/download-link', status=(404,))
        # Authorization refusal must hold even when the selected exit is dead.
        self.result['download_revoked_during_outage'] = True
        def failed_pending():
            current, tasks = self.poll_sub(a, 'exit-down')
            return (current, tasks) if any(x.get('applied') and x.get('verification') == 'failed' and x.get('cleanup') == 'pending'
                                         for t in tasks.values() for x in t.get('nodes', [])) else None
        pending, failed_tasks = lib.wait_for(failed_pending, 45)
        self.result['pending_failure_observed'] = True
        self.result['original_install_task_ids'] = [o['task_id'] for o in pending['operations']]
        self.result['initial_cleanup_task_ids'] = [o['cleanup_task_id'] for o in pending['operations']]
        # Rebind the same fixture address with the exact original authentication.
        restored = lib.TCP(address, type(proxy).RequestHandlerClass if hasattr(type(proxy), 'RequestHandlerClass') else proxy.RequestHandlerClass)
        for k,v in attrs.items(): setattr(restored,k,v)
        self.proxies['http'] = restored; self.servers.append(restored)
        threading.Thread(target=restored.serve_forever, daemon=True).start()
        restored_at = time.monotonic()
        self.result['exit_restored'] = peer.stamp()
        self.result['exit_binding_unchanged'] = auth_binding == peer.digest(json.dumps([restored.server_address,restored.username,restored.password]).encode())
        # Independent authenticated CONNECT+echo proves fixture readiness.
        with socket.create_connection(address, timeout=3) as sock:
            auth = __import__('base64').b64encode((restored.username+':'+restored.password).encode())
            sock.sendall(b'CONNECT '+self.echo.encode()+b' HTTP/1.1\r\nProxy-Authorization: Basic '+auth+b'\r\n\r\n')
            header=b''
            while b'\r\n\r\n' not in header:
                data=sock.recv(1); assert data; header+=data
            assert header.startswith(b'HTTP/1.1 200 ')
            payload=os.urandom(64);sock.sendall(payload);got=b''
            while len(got)<64:
                data=sock.recv(64-len(got));assert data;got+=data
            assert got==payload
        self.result['restored_authenticated_echo'] = True
        def done():
            v, tasks = self.poll_sub(a, 'restored-observe-only')
            return v if all(o['cleanup']=='confirmed' for o in v['operations']) else None
        try:
            complete = lib.wait_for(done, max(0, 90-(time.monotonic()-restored_at)))
            self.result['same_intent_recovered_within_90'] = True
            self.result['recovery_seconds'] = round(time.monotonic()-restored_at, 6)
        except AssertionError:
            self.result['same_intent_recovered_within_90'] = False
            self.result['recovery_seconds'] = round(time.monotonic()-restored_at, 6)
            raise
        self.fetch(url, status=(404,))
        lib.wait_for(lambda: self.denied(ra), 12)
        rb()
        assert safe_sub(self.http.api('GET', '/api/v1/subscriptions/'+b['id'])) == b_before
        self.result['other_identity_unchanged_and_forwarding'] = True
        self.result['revoked_identity_rejected_after_restore'] = True
        assert [o['task_id'] for o in complete['operations']] == self.result['original_install_task_ids']
        self.http.api('DELETE', '/api/v1/subscriptions/'+a['id'], body)
        self.result['exact_delete_replay_after_auto_recovery'] = True
        self.peer(n, 'outage-recovered')
        pa.stop(); pb.stop(); self.delete(b); self.archive(route)
        lib.wait_for(lambda: self.free(n), 90)
        self.result['product_cleanup'] = dict(confirmed=True, pool_rebound=True, before_tool_stop=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('chain', choices=['peer','outage'])
    p.add_argument('--root', type=Path, required=True)
    args = p.parse_args()
    os.umask(0o077)
    root = args.root.resolve()
    assert root.is_relative_to(ROOT/'.local/d07') and not root.exists()
    root.mkdir(mode=0o700)
    # Freeze and validate all helper/source bytes against preparation manifest.
    manifest=json.loads((SOURCE.parent/'source-manifest.json').read_text())
    assert all(peer.digest((SOURCE/k).read_bytes())==v for k,v in manifest.items())
    subprocess.run(['sha256sum','-c','SHA256SUMS'],cwd=FIXED,check=True,stdout=subprocess.DEVNULL)
    run=Run(root,FIXED/'meshstrata-controller',FIXED/'meshstrata-agent',FIXED/'mihomo')
    run.result=dict(chain=args.chain,result='fail',started=peer.stamp(),peers=[],intent_timeline=[],source_commit=FIXED.name)
    CaptureHTTP.journal=root/'http-private.jsonl';lib.HTTP=CaptureHTTP
    run.target=lib.http.server.ThreadingHTTPServer(('127.0.0.1',0),lib.Target)
    echo=lib.TCP(('127.0.0.1',0),fixed.LongEcho)
    run.echo='127.0.0.1:%d'%echo.server_address[1]
    run.proxies={}
    if args.chain=='outage':
        proxy=lib.TCP(('127.0.0.1',0),fixed.r03.counted(lib.HTTPProxy))
        proxy.username='local';proxy.password=secrets.token_urlsafe(24)
        proxy.canary=run.echo;proxy.target_port=run.target.server_address[1]
        proxy.stats=dict(accepted=0,rejected=0);proxy.stats_lock=threading.Lock()
        run.proxies['http']=proxy;run.passwords.append(proxy.password)
    run.servers=[run.target,echo,*run.proxies.values()]
    for server in run.servers: threading.Thread(target=server.serve_forever,daemon=True).start()
    try:
        getattr(run,args.chain+'_chain')()
        run.result['result']='pass'
    except Exception as e:
        run.result.update(error_class=type(e).__name__)
        lib.write(root/'exception-private.txt',traceback.format_exc())
    finally:
        run.save()
        try:
            run.close()
            assert all(p.p.poll() is not None for p in run.processes)
            run.result['tool_shutdown']='owned CLI/client exited and normal stop-runtime API sockets absent'
        except Exception:
            run.result['tool_shutdown']='failed';lib.write(root/'shutdown-private.txt',traceback.format_exc())
        for server in run.servers:
            with contextlib.suppress(Exception):server.shutdown();server.server_close()
        if hasattr(run,'reality'):run.reality.shutdown();run.reality.server_close()
        try:run.result['log_scan']=fixed.scan(run)
        except Exception:run.result['log_scan']=dict(result='failed')
        run.result['ended']=peer.stamp();run.save()
    print(json.dumps({k:v for k,v in run.result.items() if k not in ('peers','intent_timeline')}))
    raise SystemExit(0 if run.result['result']=='pass' else 1)


if __name__=='__main__':main()
