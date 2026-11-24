#!/usr/bin/env python3
"""Continue c1's exact preserved history after its harness-only duplicate DELETE.

Uses ordinary CLIs/API for every state transition. An offline index supplies
public IDs for complete historical inspection, plus the captured fixture login.
Normal startup must restore owned internal listeners before cleanup can count.
"""
import argparse
import base64
import contextlib
import hashlib
import importlib.util
import json
import socket
import struct
import threading
import time
from pathlib import Path

spec = importlib.util.spec_from_file_location('r06', Path(__file__).with_name('local.py'))
r06 = importlib.util.module_from_spec(spec); spec.loader.exec_module(r06)
lib = r06.lib

def peer(node):
    with socket.socket(socket.AF_UNIX) as s:
        s.connect(str(Path(node['cfg']['state_dir'])/'runtime/api/m.sock'))
        pid, _, _ = struct.unpack('3i', s.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
    return dict(pid=pid, start=(Path('/proc')/str(pid)/'stat').read_text().split()[21])

def main():
    p = argparse.ArgumentParser()
    for key in ('root', 'controller', 'agent', 'mihomo', 'evidence'): p.add_argument('--'+key, type=Path, required=True)
    args = p.parse_args(); root = args.root.resolve()
    assert root.is_relative_to(r06.ROOT/'.local/r06') and root.is_dir()
    assert not args.evidence.exists()
    assert hashlib.sha256(args.mihomo.read_bytes()).hexdigest() == lib.LOCKED_SHA
    phase = args.evidence.stem
    source = root/(phase+'-source'); source.mkdir(mode=0o700)
    for name in ('local.py', 'resume.py'): lib.write(source/name, Path(__file__).with_name(name).read_bytes())
    credential = json.loads((root/'continuation-secret.json').read_text())
    index = json.loads((root/'continuation-index.json').read_text())
    assert len(index['subscription_ids']) <= 200 and len(index['route_ids']) <= 200
    old_patterns = list({value for path in [root/'scan-patterns.json', *root.glob('*-all-patterns.json')] for value in json.loads(path.read_text())})
    run = r06.Run(root, args.controller.resolve(), args.agent.resolve(), args.mihomo.resolve())
    run.proxies = {}; run.ccfg = root/'controller.json'
    cfg = json.loads(run.ccfg.read_text())
    run.origin = cfg['secure']['public_origin']; run.node_origin = cfg['secure']['controller_url']
    run.password = credential['password']; run.passwords.append(run.password)
    run.echo = cfg['secure']['egress_probes'][0]
    host, number = run.echo.rsplit(':', 1); assert host == '127.0.0.1'
    echo = lib.TCP((host, int(number)), r06.LongEcho)
    threading.Thread(target=echo.serve_forever, daemon=True).start()
    result = dict(result='fail', mode='same_private_history_continuation', checks=run.evidence, previous_result='cli-c1.json remains fail', binary_sha256={k:hashlib.sha256(getattr(args,k).read_bytes()).hexdigest() for k in ('controller','agent','mihomo')})
    try:
        run.cp = run.launch(run.controller, run.ccfg, phase+'-controller')
        run.http = lib.HTTP(run.origin, root/'controller-keys/web-ca.pem')
        lib.wait_for(lambda: run.http.api('GET', '/readyz'), 30); run.login()
        for path in sorted(root.glob('a[0-9]/agent.json')):
            cfg = json.loads(path.read_text())
            node = dict(id=cfg['control']['node_id'], path=path, cfg=cfg, sockets=cfg['runtime']['provisioning']['sockets'])
            run.agents.append(node)
        # Restored receiving bundles must be ready before their senders probe.
        for node in reversed(run.agents):
            start = time.monotonic(); node['process'] = run.launch(run.agent, node['path'], phase+'-'+node['path'].parent.name)
            lib.wait_for(lambda n=node: run.current_observation(n['id']), max(0, 55-(time.monotonic()-start)))
        assert len(run.agents) == 3
        before = [dict(node_id=n['id'], owned=peer(n), ports=sorted(run.owned_ports(n))) for n in run.agents]
        assert len(before[1]['ports']) == 2 and len(before[2]['ports']) == 1, 'normal recovery did not restore the two retiring-sibling preconditions'
        lib.write(root/(phase+'-owned-before.json'), before)
        run.record('same_history_normal_recovery_restored_two_middle_and_one_terminal_owned_internal_listener')
        histories = {key:run.http.api('GET', '/api/v1/routes/'+key+'/history') for key in index['route_ids']}
        for key in index['subscription_ids']: run.delete(dict(id=key))
        subscriptions = []
        for key in index['subscription_ids']:
            v = run.http.api('GET', '/api/v1/subscriptions/'+key)
            assert v['revoked_at'] and all(o['cleanup'] == 'confirmed' for o in v['operations'])
            subscriptions.append(dict(id=key, revoked_at=v['revoked_at'], operations=[{k:o[k] for k in ('id','state','cleanup','task_id','cleanup_task_id') if k in o} for o in v['operations']]))
        lib.write(root/(phase+'-final-subscriptions.json'), subscriptions)
        for key in reversed(index['route_ids']): run.archive(dict(id=key))
        for n in run.agents:
            start = time.monotonic(); lib.wait_for(lambda n=n: run.free(n), 90)
            run.rebinds.append(dict(node_id=n['id'], elapsed_seconds=round(time.monotonic()-start,3)))
        after = [dict(node_id=n['id'], owned=peer(n), ports=sorted(run.owned_ports(n))) for n in run.agents]
        assert all(a['owned'] == b['owned'] and not b['ports'] for a,b in zip(before,after)), 'cleanup used a kernel replacement or left an owned pool listener'
        lib.write(root/(phase+'-owned-after.json'), after)
        assert histories == {key:run.http.api('GET', '/api/v1/routes/'+key+'/history') for key in index['route_ids']}
        run.record('all_fourteen_subscription_cleanups_confirmed_eleven_route_archives_history_immutable')
        run.record('all_three_pools_rebound_with_same_owned_kernel_pid_start_after_product_cleanup')
        for n in run.agents:
            n['process'].stop(); n['process'] = run.launch(run.agent, n['path'], phase+'-after-cleanup-'+n['path'].parent.name)
            lib.wait_for(lambda n=n: run.http.api('GET', '/api/v1/nodes/'+n['id'])['control'] == 'online', 40)
            assert not run.owned_ports(n) and run.free(n)
        run.record('normal_agent_restart_after_cleanup_permanent_tombstones_no_pool_resurrection')
        result.update(result='pass', rebinds=run.rebinds, subscription_count=len(subscriptions), route_count=len(index['route_ids']), kernel_before=before, kernel_after=after)
    finally:
        run.close()
        assert all(p.p.poll() is not None for p in run.processes)
        echo.shutdown(); echo.server_close()
        r06.scan(run, root/(phase+'-new-patterns.json'))
        patterns = set(old_patterns+json.loads((root/(phase+'-new-patterns.json')).read_text()))
        decoded = [base64.b64decode(v) for v in patterns]
        logs = list(root.rglob('*.log'))
        for path in logs:
            raw = path.read_bytes(); assert not any(v in raw for v in decoded), 'actual generated secret matched log'
        lib.write(root/(phase+'-all-patterns.json'), sorted(patterns))
        result.update(scan=dict(log_files=len(logs),patterns=len(patterns),findings=0), tool_sha256={name:hashlib.sha256((source/name).read_bytes()).hexdigest() for name in ('local.py','resume.py')})
        lib.write(args.evidence, result)

if __name__ == '__main__': main()
