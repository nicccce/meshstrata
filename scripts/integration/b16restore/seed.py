#!/usr/bin/env python3
"""Prepare one real, cold schema15 policy baseline; never builds or signs inputs."""
import argparse
import contextlib
import importlib.util
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import traceback

sys.dont_write_bytecode = True
from preflight import ROOT, capacity, sha
from checks import cold_database, policy


def load(name, relative):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def write(path, value):
    path.write_text(json.dumps(value, indent=2) + '\n')
    path.chmod(0o600)


def inside(index):
    descriptor = json.loads((index / 'input.json').read_text())
    out, roles = Path(descriptor['out']), descriptor['roles']
    assert out.parent == Path('/tmp') and out.name.startswith('meshstrata-b16restore-seed-')
    assert (out / 'owner.json').read_bytes() == (index / 'owner.json').read_bytes()
    assert os.readlink('/proc/self/ns/net') != descriptor['host_net']
    subprocess.run(['ip', 'link', 'set', 'lo', 'up'], check=True)
    lib = load('restore_seed_q1a', 'scripts/integration/i04q1a/local.py').lib
    PolicyAPI = load('restore_seed_policy', 'scripts/integration/b16logpolicy/contract.py').PolicyAPI
    source = out / 'source'
    source.mkdir(mode=0o700)
    run = lib.Run(source, Path(roles['controller']['path']), Path(roles['agent']['path']), Path(descriptor['mihomo']))
    server = lib.TCP(('127.0.0.1', 0), lib.Echo)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    run.echo, run.proxies = '127.0.0.1:' + str(server.server_address[1]), {}
    phase, failure, node = 'normal_Controller_Agent_and_runtime', None, None
    proof, began = dict(roles=roles), time.monotonic()

    def health():
        result = subprocess.run([str(run.agent), 'healthcheck', '-config', str(node['path'])],
                                capture_output=True, timeout=5)
        assert result.returncode == 0
        return json.loads(result.stdout)['log_policy']

    try:
        run.start_controller()
        assert run.http.api('GET', '/api/v1/settings/location')['enabled'] is False
        run.business_materials()
        node = run.node(('ss2022',))
        actual = dict(controller=sha(Path('/proc', str(run.cp.p.pid), 'exe')),
                      agent=sha(Path('/proc', str(node['process'].p.pid), 'exe')))
        assert all(actual[role] == roles[role]['sha256'] for role in actual)
        proof['actual_executables'] = actual
        controller_state = Path(json.loads(run.ccfg.read_text())['state_dir'])
        node_state = Path(node['cfg']['state_dir'])
        api = PolicyAPI(run.http, node['id'])
        # Let ordinary enrollment synchronize its first report; do not race it.
        lib.wait_for(lambda: api.node_status().get('actual'), 12)
        phase = 'real_base_policy_and_consumed_debug'
        base_policy = dict(level='info', file_bytes=2048, files=3, total_bytes=6144, retention_seconds=120)
        saved = api.save(base_policy)
        api.confirmed(saved, 'info')
        debug_body = dict(expected_revision=saved['revision'], idempotency_key=lib.ident('restoredebug'), duration_seconds=6)
        debug = run.http.api('POST', '/api/v1/settings/logs/debug', debug_body)
        api.confirmed(debug, 'debug')
        lib.wait_for(lambda: policy(controller_state)['consumed'] and policy(node_state)['consumed'], 10)
        observed = health()
        assert observed['effective_level'] == 'info' and observed['debug_state'] == 'expired'
        # One ordinary TLS error provides a disposable stream file to exclude.
        port = int(run.origin.rsplit(':', 1)[1])
        with socket.create_connection(('127.0.0.1', port), timeout=2) as sock:
            sock.sendall(b'GET / HTTP/1.0\r\n\r\n')
            with contextlib.suppress(OSError): sock.recv(256)
        phase = 'normal_cold_stop'
        run.cp.stop()
        node['process'].stop()
        run.cli(run.agent, 'stop-runtime', node['path'])
        proof['cold_database'] = cold_database(controller_state / 'controller.db', 15)
        proof['controller_policy'] = policy(controller_state)
        proof['agent_policy'] = policy(node_state)
        assert proof['controller_policy']['consumed'] and proof['agent_policy']['consumed']
        assert proof['controller_policy']['revision'] == proof['agent_policy']['revision'] == debug['revision']
        assert proof['controller_policy']['policy'] == proof['agent_policy']['policy'] == base_policy
        proof['source_disposable_stream_files'] = sum(len(list((state / 'logs').glob('*.log')))
                                                       for state in (controller_state, node_state))
        assert proof['source_disposable_stream_files'] > 0
        proof['node_identity_sha256'] = sha(node_state / 'identity/management-identity.json')
        private = dict(origin=run.origin, controller_config=str(run.ccfg), agent_config=str(node['path']),
            controller_state=str(controller_state), agent_state=str(node_state), node_id=node['id'],
            password=run.password, debug_request=debug_body, debug_response=debug,
            base_policy=base_policy, old_session=[dict(name=c.name,value=c.value,domain=c.domain,path=c.path)
                                                for c in run.http.jar])
        write(out / 'private-baseline.json', private)
        phase = 'cold_baseline_prepared'
    except BaseException as error:
        failure = dict(first_step=phase, type=type(error).__name__)
        (out / 'private-traceback.txt').write_text(traceback.format_exc())
    finally:
        with contextlib.suppress(Exception): run.close()
        for owned in [server, getattr(run, 'reality', None)]:
            if owned:
                owned.shutdown(); owned.server_close()
        proof['all_registered_processes_exited'] = all(p.p.poll() is not None for p in run.processes)
        data = dict(status='seed_failed' if failure else 'cold_baseline_prepared', failure=failure,
            phase=phase, proof=proof, seconds=time.monotonic() - began,
            recovery_backup_run=False, recovery_restore_run=False)
        write(out / 'seed-result.json', data); write(index / 'seed-result.json', data)
        write(ROOT / '.local/b16-recovery-qa.json', dict(status=data['status'], failure=failure,
            private_seed_index=str(index.relative_to(ROOT)), recovery_backup_run=False, recovery_restore_run=False))
        print(json.dumps(dict(status=data['status'], failure=failure)), flush=True)
    return 1 if failure else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', type=Path, required=True)
    parser.add_argument('--inside', action='store_true')
    args = parser.parse_args()
    if args.inside: return inside(args.run.resolve())
    approved = json.loads((ROOT / 'scripts/integration/b16logpolicy/evidence.json').read_text())
    roles = approved['roles']
    for item in roles.values(): assert sha(item['path']) == item['sha256']
    mihomo = ROOT / '.local/b16rc-delivery/meshstrata-b16-local-rc1/roles/node/mihomo'
    assert sha(mihomo) == '19cbe7ba1523a92ed2d0a30716ea093de57db05b7844db23de2b9c21fd7a1afa'
    free = capacity(); assert free['root'] >= 16 << 20 and free['tmp'] >= 48 << 20
    index = args.run.resolve()
    assert index.parent == ROOT / '.local/b16restore' and not index.exists()
    os.umask(0o077); index.mkdir(mode=0o700, parents=True)
    out = Path(tempfile.mkdtemp(prefix='meshstrata-b16restore-seed-', dir='/tmp'))
    write(index / 'owner.json', dict(purpose='schema15 recovery QA baseline', out=str(out)))
    (out / 'owner.json').write_bytes((index / 'owner.json').read_bytes())
    (index / 'private-output').write_text(str(out) + '\n')
    write(index / 'input.json', dict(out=str(out), roles=roles, mihomo=str(mihomo), host_net=os.readlink('/proc/self/ns/net')))
    group = Path('/sys/fs/cgroup') / ('meshstrata-b16restore-seed-' + str(time.monotonic_ns()))
    group.mkdir(); (group / 'memory.max').write_text(str(512 << 20)); (index / 'owned-cgroup').write_text(str(group) + '\n')
    def join(): (group / 'cgroup.procs').write_text(str(os.getpid()))
    stop, low = threading.Event(), threading.Event()
    def watch():
        while not stop.wait(.25):
            free = capacity()
            if free['root'] < 16 << 20 or free['tmp'] < 32 << 20:
                low.set(); (group / 'cgroup.kill').write_text('1'); return
    watcher = threading.Thread(target=watch, daemon=True); watcher.start(); forced = False
    try:
        result = subprocess.run(['unshare', '--net', '--fork', '--kill-child=KILL', 'python3', '-B',
            str(Path(__file__).resolve()), '--run', str(index), '--inside'], preexec_fn=join)
    finally:
        stop.set(); watcher.join(2)
        if (group / 'cgroup.procs').read_text().strip():
            forced = True; (group / 'cgroup.kill').write_text('1')
            for _ in range(100):
                if not (group / 'cgroup.procs').read_text().strip(): break
                time.sleep(.05)
        group.rmdir()
        if (index / 'seed-result.json').exists():
            data = json.loads((index / 'seed-result.json').read_text()); data['cleanup'] = dict(
                owned_cgroup_removed=True, forced_cleanup=forced, low_space_abort=low.is_set())
            write(index / 'seed-result.json', data); write(out / 'seed-result.json', data)
    return result.returncode


if __name__ == '__main__': raise SystemExit(main())
