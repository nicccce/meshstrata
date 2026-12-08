#!/usr/bin/env python3
"""Independent real subscription usage acceptance. Never compiles or writes Git."""
import argparse
import contextlib
import hashlib
import json
import os
from pathlib import Path
import signal
import socketserver
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import traceback

sys.dont_write_bytecode = True
from preflight import ROOT, MIHOMO_SHA256, free, inspect, sha
from checks import snapshot
from traffic import Held, native_snapshot


def write(path, value):
    path.write_text(json.dumps(value, indent=2) + '\n')
    path.chmod(0o600)


def inside(index):
    descriptor = json.loads((index / 'input.json').read_text())
    out = Path(descriptor['out'])
    assert out.parent == Path('/tmp') and out.name.startswith('meshstrata-b16usage-')
    assert (out / 'owner.json').read_bytes() == (index / 'owner.json').read_bytes()
    assert os.readlink('/proc/self/ns/net') != descriptor['host_net']
    subprocess.run(['ip', 'link', 'set', 'lo', 'up'], check=True)
    from fixture import TraceReads, lib, make
    inputs = descriptor['inputs']
    recorder = TraceReads()
    r = make(inputs, out, recorder)
    r.proxies = {}
    servers, held, phases = [], [], []
    result, phase, failure = 'fail', 'ordinary_managed_fixture', None
    browser = None
    proof = dict(artifacts={key: value for key, value in inputs.items()
                            if key not in ('assets', 'dist', 'api_file', 'backend_file', 'ui_file')})
    started = time.monotonic()

    class Echo(socketserver.BaseRequestHandler):
        def handle(self):
            self.request.settimeout(180)
            with contextlib.suppress(OSError):
                while data := self.request.recv(65536):
                    self.request.sendall(data)

    def subscribe(name, routes, profile):
        preferences = dict(mode='tun', ipv6=False, business_udp=False, all_routes_group=True,
                           group_by_exit=True, selections=[], dns=dict(bootstrap=['192.0.2.53'],
                           proxy_servers=['192.0.2.53'], business=['https://192.0.2.53/dns-query']))
        created = r.http.api('POST', '/api/v1/subscriptions', dict(
            expected_revision=0, idempotency_key=lib.ident('create'), name=name,
            expires_at=lib.stamp(3600), profile=profile, routes=routes, preferences=preferences,
            initial_selections=[dict(name='All-Proxies', route_id=routes[0]['id'])]))
        sub = lib.wait_for(lambda: r.confirmed(created['id']), 90)
        url = r.copy(sub['id'])
        anonymous = lib.HTTP(r.origin, out / 'browser-tls/ca.pem')
        raw, headers, _ = anonymous.raw('GET', url.removeprefix(r.origin), authenticated=False)
        assert headers['Cache-Control'] == 'no-store'
        config = json.loads(raw)
        assert config['tun']['enable'] and len(config['proxies']) == len(routes)
        r.passwords.extend(row.get('password', row.get('uuid', '')) for row in config['proxies'])
        lib.write(out / (name[-1] + '-full-subscription.json'), config)
        return sub, config

    def authority(sub):
        # This is a read-only audit of the real Controller database, never a synthetic join or write.
        db = Path(json.loads(r.ccfg.read_text())['state_dir']) / 'controller.db'
        connection = sqlite3.connect('file:' + str(db) + '?mode=ro', uri=True)
        connection.row_factory = sqlite3.Row
        try:
            rows = connection.execute('''
                SELECT e.id AS entry_id, e.listener_id, l.node_id, i.id AS identity_id, i.generation
                FROM subscription_entries e JOIN listeners l ON l.id=e.listener_id
                JOIN entry_identities i ON i.entry_id=e.id
                WHERE e.subscription_id=? AND e.revoked_at IS NULL AND i.revoked_at IS NULL
            ''', (sub['id'],)).fetchall()
        finally:
            connection.close()
        by_id = {entry['id']: entry for entry in sub['entries']}
        assert len(rows) == len(by_id)
        output = []
        for raw in rows:
            value = dict(raw)
            entry = by_id[value['entry_id']]
            assert entry['identity_id'] == value['identity_id'] and entry['generation'] == value['generation']
            value['route'] = entry['route']
            output.append(value)
        return output

    def client(config, sub, route):
        entry = next(row for row in sub['entries'] if row['route'] == route)
        selected = [row for row in config['proxies'] if row['port'] == entry['port']]
        assert len(selected) == 1
        cfg = json.loads(json.dumps(config))
        port = lib.port()
        cfg.update(hosts={'test.local': '127.0.0.1'}, tun={'enable': False},
                   **{'mixed-port': port, 'bind-address': '127.0.0.1', 'log-level': 'warning'})
        cfg['dns'].update(**{'use-hosts': True, 'use-system-hosts': False,
                             'listen': '127.0.0.1:' + str(lib.port())})
        cfg['rules'] = ['MATCH,' + selected[0]['name']]
        directory = out / lib.ident('client')
        directory.mkdir(mode=0o700)
        lib.write(directory / 'config.json', cfg)
        lib.write(directory / 'full-default-tun.json', config)
        for file in ('full-default-tun.json', 'config.json'):
            tested = subprocess.run([str(r.mihomo), '-t', '-d', str(directory), '-f', str(directory / file)],
                                    capture_output=True, timeout=20)
            (directory / (file + '.check-private.txt')).write_bytes(tested.stdout + tested.stderr)
            assert tested.returncode == 0, file + ' rejected by pinned client'
        process = lib.Owned([r.mihomo, '-d', directory, '-f', directory / 'config.json'],
                            directory / 'kernel.log', start_new_session=True)
        r.processes.append(process)
        def listening():
            import socket
            with socket.create_connection(('127.0.0.1', port), timeout=1):
                return True
        lib.wait_for(listening, 20)
        assert sha(Path('/proc', str(process.p.pid), 'exe')) == MIHOMO_SHA256
        return port

    def query(label, sub, mappings, amounts, offline=False):
        nonlocal phase, browser
        phase = label + '_native_reference'
        folder = out / label
        folder.mkdir(mode=0o700)
        expectation = dict(subscription_id=sub['id'], subscription_revision=sub['revision'],
                           desired_revision=sub['desired_revision'], entries=[])
        for value in mappings:
            row = dict(value)
            row.pop('listener_id')
            row.update(connections=amounts.get(value['route']['id'], (0, 0))[0],
                       bytes_each_direction=amounts.get(value['route']['id'], (0, 0))[1])
            if offline and value['node_id'] == ingress['id']:
                row['offline'] = True
            expectation['entries'].append(row)
        available = sum(not row.get('offline') for row in expectation['entries'])
        expectation.update(state='available' if available == len(mappings) else 'partial' if available else 'unavailable',
                           coverage='complete' if available == len(mappings) else 'partial' if available else 'none')
        reference = {}
        for node in (ingress, exit_node):
            if offline and node['id'] == ingress['id']:
                continue
            reference[node['id']] = native_snapshot(node['cfg']['state_dir'], MIHOMO_SHA256)
        # These private reference reads precede both browser idle windows and do not originate from Agent.
        write(folder / 'native-reference.json', reference)
        for value in expectation['entries']:
            if value.get('offline'):
                continue
            mapping = next(item for item in mappings if item['entry_id'] == value['entry_id'])
            row = reference[value['node_id']]['listeners'].get(mapping['listener_id'], {})
            assert row.get('connections', 0) == value['connections']
            assert row.get('upload', 0) == row.get('download', 0) == value['bytes_each_direction']
        phase = label + '_real_UI'
        metadata = dict(root=str(ROOT), output=str(folder), origin=r.origin, password=r.password,
                        web_cert=str(out / 'browser-tls/web.pem'), subscription_name=sub['name'],
                        expected=expectation, assets=inputs['assets'])
        write(folder / 'input.json', metadata)
        environment = dict(os.environ, LD_LIBRARY_PATH=str(ROOT / '.local/browser-check/libs/usr/lib/x86_64-linux-gnu'),
                           FONTCONFIG_FILE=str(ROOT / '.local/browser-check/fonts.conf'))
        with (folder / 'browser.log').open('wb') as log:
            browser = subprocess.Popen(['node', str(Path(__file__).with_name('journey.mjs')), str(folder / 'input.json')],
                                       env=environment, stdout=log, stderr=log, start_new_session=True)
        assert browser.wait(timeout=90) == 0, 'real Usage page assertion failed'
        response = json.loads((folder / 'response.json').read_text())
        observed = snapshot(response, expectation)
        ui = json.loads((folder / 'browser-result.json').read_text())
        phase = label + '_Agent_trace'
        samples = recorder.snapshot()
        for which in ('before', 'after'):
            start = ui['bounds']['idle_' + which + '_start']
            end = ui['bounds']['idle_' + which + '_end']
            assert not any(start <= row['at'] <= end for row in samples), 'Agent sampled during page idle'
        start, end = ui['bounds']['click_at'], ui['bounds']['response_at']
        actual_reads = [row for row in samples if start <= row['at'] <= end]
        wanted_nodes = {row['node_id'] for row in expectation['entries'] if not row.get('offline')}
        assert {row['node'] for row in actual_reads} == wanted_nodes
        assert all(sum(row['node'] == node for row in actual_reads) == 1 for node in wanted_nodes)
        observed.update(stage=label, usage_requests=ui['usage_requests'], kernel_reads=len(actual_reads),
                        idle_before_reads=0, idle_after_reads=0, real_UI=True,
                        matched_assets=len(ui['served_assets']))
        phases.append(observed)
        write(out / 'phases.json', phases)
        print(json.dumps(dict(stage=label, state=observed['state'], coverage=observed['coverage'])), flush=True)

    try:
        assert sha(r.controller) == inputs['roles']['controller']['sha256']
        assert sha(r.agent) == inputs['roles']['agent']['sha256'] and sha(r.mihomo) == MIHOMO_SHA256
        canary = lib.TCP(('127.0.0.1', 0), lib.Echo)
        target = lib.TCP(('127.0.0.1', 0), Echo)
        servers.extend([canary, target])
        r.echo = '127.0.0.1:' + str(canary.server_address[1])
        for server in servers:
            threading.Thread(target=server.serve_forever, daemon=True).start()
        r.start_controller()
        assert r.http.api('GET', '/api/v1/settings/location')['enabled'] is False
        r.business_materials()
        servers.append(r.reality)
        exit_node = r.node(('ss2022',))
        ingress = r.node(('ss2022',))
        # Routes sharing a terminal default exit must share its immutable policy
        # pin. The legacy helper otherwise creates two distinct default policies,
        # which the normal subscription compiler correctly rejects as ambiguous.
        default_policy = r.default_policy(exit_node)
        r.default_policy = lambda node: default_policy
        shared = r.route([ingress, exit_node], name='Usage shared route')
        direct = r.route([exit_node], name='Usage direct route')
        profile = r.profile('Usage controlled MATCH')
        A, config_A = subscribe('Usage independent A', [shared, direct], profile)
        B, config_B = subscribe('Usage independent B', [shared], profile)
        map_A, map_B = authority(A), authority(B)
        a_shared = next(row for row in map_A if row['route'] == shared)
        b_shared = next(row for row in map_B if row['route'] == shared)
        assert a_shared['identity_id'] != b_shared['identity_id']
        assert a_shared['listener_id'] != b_shared['listener_id']
        proof['real_authority'] = dict(shared_route_pin=True, independent_identities_and_listeners=True,
                                       A_entries=len(map_A), B_entries=len(map_B), readonly_database_join=True)
        proof['frontend_mode'] = r.frontend_mode
        proof['actual_processes'] = dict(controller=sha(Path('/proc', str(r.cp.p.pid), 'exe')),
                                        agents=[sha(Path('/proc', str(node['process'].actual_pid), 'exe'))
                                                for node in (ingress, exit_node)])
        assert proof['actual_processes']['controller'] == inputs['roles']['controller']['sha256']
        assert all(value == inputs['roles']['agent']['sha256'] for value in proof['actual_processes']['agents'])
        port_A, port_B = client(config_A, A, shared), client(config_B, B, shared)
        query('01_initial_zero_A', A, map_A, {})
        held_A = Held(port_A, target.server_address[1], 65536)
        held_B = Held(port_B, target.server_address[1], 32768)
        held.extend([held_A, held_B])
        query('02_active_A', A, map_A, {shared['id']: (1, 65536)})
        query('03_active_B', B, map_B, {shared['id']: (1, 32768)})
        held_A.close()
        query('04_A_closed', A, map_A, {})
        query('05_B_still_active', B, map_B, {shared['id']: (1, 32768)})
        held_B.close()
        query('06_B_closed_zero', B, map_B, {})
        ingress['process'].stop()
        lib.wait_for(lambda: r.http.api('GET', '/api/v1/nodes/' + ingress['id'])['control'] != 'online', 20)
        query('07_A_real_partial', A, map_A, {}, offline=True)
        query('08_B_real_offline', B, map_B, {}, offline=True)
        proof['versions'] = {name: json.loads(subprocess.run([str(getattr(r, name)), 'version'],
                             capture_output=True, check=True, timeout=10).stdout) for name in ('controller', 'agent')}
        result, phase = 'pass', 'complete'
    except BaseException as error:
        failure = dict(first_step=phase, type=type(error).__name__)
        (out / 'private-traceback.txt').write_text(traceback.format_exc())
    finally:
        if browser and browser.poll() is None:
            os.killpg(browser.pid, signal.SIGTERM)
            with contextlib.suppress(subprocess.TimeoutExpired):
                browser.wait(10)
        for connection in held:
            connection.close()
        with contextlib.suppress(Exception):
            r.close()
        if hasattr(r, 'proxy_server'):
            servers.append(r.proxy_server)
        for server in servers:
            with contextlib.suppress(Exception):
                server.shutdown()
                server.server_close()
        proof['registered_processes_exited'] = all(process.p.poll() is not None for process in r.processes)
        write(out / 'kernel-reads.json', recorder.snapshot())
        proof['phases'] = phases
        record = dict(result=result, failure=failure, phase=phase, proof=proof, seconds=time.monotonic() - started)
        write(out / 'result.json', record)
        write(index / 'result.json', record)
        write(ROOT / '.local/b16-usage-qa.json', dict(status=result, failure=failure,
                                                   private_index=str(index.relative_to(ROOT))))
        print(json.dumps(dict(result=result, failure=failure)), flush=True)
    return 0 if result == 'pass' else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', type=Path, required=True)
    parser.add_argument('--preflight', action='store_true')
    parser.add_argument('--inside', action='store_true')
    args = parser.parse_args()
    if args.inside:
        return inside(args.run.resolve())
    state, inputs = inspect()
    print(json.dumps(state))
    if inputs is None:
        return 3
    if args.preflight:
        return 0
    assert free(ROOT) >= 32 << 20 and free('/tmp') >= 96 << 20, 'retain capacity; no instance started'
    index = args.run.resolve()
    assert index.parent == ROOT / '.local/b16usage' and not index.exists()
    os.umask(0o077)
    index.mkdir(mode=0o700, parents=True)
    out = Path(tempfile.mkdtemp(prefix='meshstrata-b16usage-', dir='/tmp'))
    owner = dict(purpose='independent real subscription usage acceptance', out=str(out), index=str(index))
    write(index / 'owner.json', owner)
    (out / 'owner.json').write_bytes((index / 'owner.json').read_bytes())
    (index / 'private-output').write_text(str(out) + '\n')
    write(index / 'input.json', dict(out=str(out), inputs=inputs, host_net=os.readlink('/proc/self/ns/net')))
    for name in ('api_file', 'backend_file', 'ui_file'):
        (index / name).write_bytes(Path(inputs[name]).read_bytes())
    group = Path('/sys/fs/cgroup') / ('meshstrata-b16usage-' + str(time.monotonic_ns()))
    group.mkdir()
    (index / 'owned-cgroup').write_text(str(group) + '\n')
    def join():
        (group / 'cgroup.procs').write_text(str(os.getpid()))
    forced = False
    monitor_stop = threading.Event()
    low_space = threading.Event()
    def monitor():
        while not monitor_stop.wait(0.25):
            if free(ROOT) < 32 << 20 or free('/tmp') < 64 << 20:
                low_space.set()
                (group / 'cgroup.kill').write_text('1')
                return
    watcher = threading.Thread(target=monitor, daemon=True)
    watcher.start()
    try:
        process = subprocess.run(['unshare', '--net', '--fork', '--kill-child=KILL',
                                  'python3', '-B', str(Path(__file__).resolve()), '--run', str(index), '--inside'],
                                 preexec_fn=join, start_new_session=True)
    finally:
        monitor_stop.set()
        watcher.join(2)
        if (group / 'cgroup.procs').read_text().strip():
            forced = True
            (group / 'cgroup.kill').write_text('1')
            for _ in range(100):
                if not (group / 'cgroup.procs').read_text().strip():
                    break
                time.sleep(0.05)
        group.rmdir()
        if (index / 'result.json').exists():
            record = json.loads((index / 'result.json').read_text())
            record['proof']['cleanup'] = dict(owned_cgroup_removed=True, forced_cleanup=forced,
                                                  low_space_abort=low_space.is_set())
            write(index / 'result.json', record)
            write(out / 'result.json', record)
        elif low_space.is_set():
            write(index / 'result.json', dict(result='environment_capacity_abort',
                own_cgroup_removed=True, product_pass=False, product_failure=False))
    return process.returncode


if __name__ == '__main__':
    raise SystemExit(main())
