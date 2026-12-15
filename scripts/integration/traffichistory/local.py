#!/usr/bin/env python3
"""Verify sampled traffic using two subscriptions on a real VLESS route."""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import socket
import threading
import time
import traceback

ROOT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location('traffic_journey', ROOT / 'scripts/integration/i04journey/local.py')
journey = importlib.util.module_from_spec(spec)
spec.loader.exec_module(journey)
lib = journey.lib


class PersistentTraffic:
    def __init__(self, process, echo, payload_size):
        command = [str(value) for value in process.p.args]
        config = json.loads(Path(command[command.index('-f') + 1]).read_text())
        self.socket = socket.create_connection(('127.0.0.1', config['mixed-port']), timeout=5)
        self.socket.settimeout(5)
        self.socket.sendall(('CONNECT ' + echo + ' HTTP/1.1\r\nHost: ' + echo + '\r\n\r\n').encode())
        response = b''
        while b'\r\n\r\n' not in response and len(response) < 4096:
            chunk = self.socket.recv(1)
            if not chunk:
                raise RuntimeError('CONNECT closed')
            response += chunk
        if b' 200 ' not in response.split(b'\r\n', 1)[0]:
            raise RuntimeError('CONNECT failed')
        self.payload = b'x' * payload_size
        self.stopped = threading.Event()
        self.error = None
        self.round_trips = 0
        self.thread = threading.Thread(target=self.send, daemon=True)
        self.thread.start()

    def send(self):
        try:
            while not self.stopped.is_set():
                self.socket.sendall(self.payload)
                received = bytearray()
                while len(received) < len(self.payload):
                    chunk = self.socket.recv(len(self.payload) - len(received))
                    if not chunk:
                        raise RuntimeError('echo closed')
                    received.extend(chunk)
                if received != self.payload:
                    raise RuntimeError('echo mismatch')
                self.round_trips += 1
                self.stopped.wait(0.2)
        except Exception as error:
            if not self.stopped.is_set():
                self.error = type(error).__name__

    def close(self):
        self.stopped.set()
        self.thread.join(timeout=8)
        self.socket.close()
        if self.thread.is_alive() or self.error:
            raise RuntimeError('persistent traffic stream failed')


def history(run, kind, end_slot):
    query = f'/api/v1/traffic/history?kind={kind}&hours=1&sort=total_desc&end_slot={end_slot}'
    result = run.http.api('GET', query)
    if result['kind'] != kind or result['end_slot'] != end_slot or result['next_offset'] is not None:
        raise AssertionError('unexpected history scope or pagination')
    return result


def execute(run):
    run.start_controller()
    run.fixture()
    run.proxies = {}
    exit_node = run.setup_node(0, [])
    ingress = run.setup_node(1, [exit_node['id']])
    for node in (exit_node, ingress):
        preparation = run.ready(node['id'])['prepared']['preparation']
        node['dns'] = preparation['dns']
        node['sockets'] = preparation['sockets']
        node['endpoints'] = [dict(node['hop']['endpoint'], host='test.local')]
    route = run.route([ingress, exit_node])
    profile = run.profile()
    first, _, config_a = run.subscribe(route, profile)
    second, _, config_b = run.subscribe(route, profile)
    client_a, request_a = run.client(config_a)
    client_b, request_b = run.client(config_b)
    request_a()
    request_b()
    streams = []
    try:
        streams.append(PersistentTraffic(client_a, run.echo, 128))
        streams.append(PersistentTraffic(client_b, run.echo, 384))
        start_slot = int(time.time()) // 60
        end_slot = start_slot + 2
        # Keep the same live TCP connections across two complete UTC minutes.
        # The first observation establishes the baseline for these listeners.
        deadline = time.monotonic() + 180
        while int(time.time()) // 60 < end_slot:
            if time.monotonic() >= deadline or any(stream.error for stream in streams):
                raise RuntimeError('persistent traffic stopped before sampling')
            time.sleep(0.25)
        def observed():
            if any(stream.error for stream in streams):
                raise RuntimeError('persistent traffic stopped during sampling')
            nodes = history(run, 'node', end_slot)
            subscriptions = history(run, 'subscription', end_slot)
            routes = history(run, 'route', end_slot)
            subs = {row['id']: row for row in subscriptions['items']}
            paths = {row['id']: row for row in routes['items']}
            if first['id'] not in subs or second['id'] not in subs or route['id'] not in paths:
                return None
            a, b, line = subs[first['id']], subs[second['id']], paths[route['id']]
            if any(int(row[field]) <= 0 for row in (a, b) for field in ('received_bytes', 'transmitted_bytes')):
                return None
            for node in (ingress, exit_node):
                rows = [row for row in nodes['items'] if row['id'] == node['id'] and row.get('interface') == 'lo']
                if len(rows) != 1 or rows[0]['sample_count'] < 1 or any(int(rows[0][field]) <= 0 for field in ('received_bytes', 'transmitted_bytes')):
                    return None
            return nodes, a, b, line
        nodes, a, b, line = lib.wait_for(observed, 30)
        for field in ('received_bytes', 'transmitted_bytes', 'total_bytes'):
            if int(line[field]) != int(a[field]) + int(b[field]):
                raise AssertionError('route total differs from the two entry subscriptions')
        if a['sample_count'] < 1 or b['sample_count'] < 1 or line['sample_count'] < 1:
            raise AssertionError('expected observed subscription samples')
        if any(stream.round_trips < 10 for stream in streams):
            raise AssertionError('not enough persistent traffic')
        run.record('two_live_tcp_streams_cross_two_minute_boundaries')
        run.record('entry_subscriptions_both_receive_bidirectional_bytes')
        run.record('shared_route_equals_sum_of_subscription_bytes')
        run.record('both_nodes_report_loopback_traffic')
        return {
            'end_slot': end_slot,
            'subscription_bytes': [{key: row[key] for key in ('received_bytes', 'transmitted_bytes', 'total_bytes', 'sample_count', 'coverage')} for row in (a, b)],
            'route_bytes': {key: line[key] for key in ('received_bytes', 'transmitted_bytes', 'total_bytes', 'sample_count', 'coverage')},
            'round_trips': [stream.round_trips for stream in streams],
        }
    finally:
        for stream in streams:
            stream.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--private-root', type=Path, required=True)
    parser.add_argument('--controller', type=Path, required=True)
    parser.add_argument('--agent', type=Path, required=True)
    parser.add_argument('--mihomo', type=Path, required=True)
    args = parser.parse_args()
    os.umask(0o077)
    args.private_root.mkdir(mode=0o700, parents=False, exist_ok=False)
    root = args.private_root.resolve()
    run = journey.Journey(root, args.controller.resolve(), args.agent.resolve(), args.mihomo.resolve())
    assert hashlib.sha256(run.mihomo.read_bytes()).hexdigest() == lib.LOCKED_SHA
    target = lib.http.server.ThreadingHTTPServer(('127.0.0.1', 0), lib.Target)
    echo = lib.TCP(('127.0.0.1', 0), lib.Echo)
    run.target = target
    run.echo = '127.0.0.1:%d' % echo.server_address[1]
    for server in (target, echo):
        threading.Thread(target=server.serve_forever, daemon=True).start()
    result = 'fail'
    failure = None
    measures = None
    try:
        measures = execute(run)
        result = 'pass'
    except Exception as error:
        lib.write(root / 'private-error.txt', traceback.format_exc())
        failure = {'type': type(error).__name__, 'checks_completed': len(run.evidence)}
    finally:
        run.close()
        cleanup = all(process.p.poll() is not None for process in run.processes)
        scan = run.scan()
        if not cleanup or scan['findings']:
            result = 'fail'
        lib.write(root / 'result.json', {
            'result': result, 'failure': failure, 'checks': run.evidence, 'measurements': measures,
            'owned_processes_stopped': cleanup, 'log_scan': scan,
            'binary_sha256': {name: hashlib.sha256(getattr(run, name).read_bytes()).hexdigest() for name in ('controller', 'agent', 'mihomo')},
        })
        for server in (target, echo, getattr(run, 'reality', None)):
            if server:
                server.shutdown()
                server.server_close()
    return 0 if result == 'pass' else 1


if __name__ == '__main__':
    raise SystemExit(main())
