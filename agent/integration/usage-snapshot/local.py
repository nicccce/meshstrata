#!/usr/bin/env python3
"""One-shot usage smoke with ordinary local HTTPS login and real enrolled Agent.

Requires an owned network namespace. Uses new state only, no service manager.
Both explicit role files and their UI manifest should be the QA candidate bytes.
"""
import argparse, contextlib, hashlib, importlib.util, json, os, socket, sys, threading, time
from pathlib import Path
sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location('usage_ordinary', ROOT / 'scripts/integration/i03c/local.py')
lib = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lib)

def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('controller', 'agent', 'mihomo', 'run', 'ui-manifest'):
        parser.add_argument('--' + name, type=Path, required=True)
    a = parser.parse_args()
    assert os.readlink('/proc/self/ns/net') != os.readlink('/proc/1/ns/net'), 'private netns required'
    assert sha(a.mihomo) == lib.LOCKED_SHA
    assert not a.run.exists(), 'preserve existing run'
    os.umask(0o077)
    a.run.mkdir(mode=0o700, parents=True)
    run = lib.Run(a.run.resolve(), a.controller.resolve(), a.agent.resolve(), a.mihomo.resolve())
    echo = lib.TCP(('127.0.0.1', 0), lib.Echo)
    target = lib.http.server.ThreadingHTTPServer(('127.0.0.1', 0), lib.Target)
    run.echo = '127.0.0.1:%d' % echo.server_address[1]
    run.target, run.proxies = target, {}
    for server in (echo, target):
        threading.Thread(target=server.serve_forever, daemon=True).start()
    streams, checks, snapshots, proof = [], [], {}, {}
    started, status = time.monotonic(), 'failed'
    def query(sub, label):
        # A new query ID is an explicit action; no idle sampling or retry loop.
        time.sleep(2.05)
        body = dict(request_id=lib.ident('usageq'))
        value = run.http.api('POST', '/api/v1/subscriptions/' + sub['id'] + '/usage/query', body)
        assert value['request_id'] == body['request_id'] and value['subscription_id'] == sub['id']
        assert value['history'] == dict(uploaded_bytes=None, downloaded_bytes=None, connections_established=None)
        assert len(value['entries']) == 1
        row = value['entries'][0]
        original = sub['entries'][0]
        assert row['entry_id'] == original['id'] and row['identity_id'] == original['identity_id'] and row['generation'] == original['generation']
        assert row['route'] == original['route']
        assert not any(k in json.dumps(value) for k in ('inboundName', 'destinationIP', 'password', 'listener_id'))
        snapshots[label] = value
        return value
    def held(client, size):
        cfg = json.loads(Path(client.p.args[-1]).read_text())
        stream = socket.create_connection(('127.0.0.1', cfg['mixed-port']), timeout=5)
        streams.append(stream)
        stream.sendall(('CONNECT ' + run.echo + ' HTTP/1.1\r\nHost: ' + run.echo + '\r\n\r\n').encode())
        header = b''
        while not header.endswith(b'\r\n\r\n'):
            header += stream.recv(1)
            assert len(header) < 4096
        assert b' 200 ' in header
        payload = b'x' * size
        stream.sendall(payload)
        received = b''
        while len(received) < size:
            chunk = stream.recv(size - len(received))
            assert chunk
            received += chunk
        assert received == payload
        return stream
    try:
        run.start_controller()
        manifest = json.loads(a.ui_manifest.read_text())
        for name, digest in manifest.items():
            raw, _, _ = run.http.raw('GET', '/' if name == 'index.html' else '/' + name)
            assert hashlib.sha256(raw).hexdigest() == digest, name
        proof['served_ui_files'] = len(manifest)
        proof['served_index_sha256'] = manifest['index.html']
        proof['controller_exe_sha256'] = sha('/proc/%d/exe' % run.cp.p.pid)
        run.business_materials()
        node = run.node(('ss2022',))
        proof['agent_exe_sha256'] = sha('/proc/%d/exe' % node['process'].p.pid)
        profile = run.profile('Usage smoke')
        route = run.route([node])
        sub_a, _, cfg_a = run.subscribe(route, profile)
        sub_b, _, cfg_b = run.subscribe(route, profile)
        assert sub_a['entries'][0]['identity_id'] != sub_b['entries'][0]['identity_id']
        idle = query(sub_a, 'idle_a')
        assert idle['coverage'] == 'complete' and idle['totals']['active_connections'] == '0', idle
        replay = run.http.api('POST', '/api/v1/subscriptions/' + sub_a['id'] + '/usage/query', dict(request_id=idle['request_id']))
        assert replay == idle, 'same ID resampled'
        checks.append('normal admin login/Origin/CSRF; two real subscriptions share one published route; trusted zero and ID replay')
        pa, _ = run.client(cfg_a)
        pb, _ = run.client(cfg_b)
        stream_a, stream_b = held(pa, 65536), held(pb, 32768)
        for sub, label, minimum in ((sub_a, 'active_a', 65536), (sub_b, 'active_b', 32768)):
            value = query(sub, label)
            assert value['coverage'] == 'complete' and value['totals']['active_connections'] == '1', value
            assert int(value['totals']['active_uploaded_bytes']) >= minimum and int(value['totals']['active_downloaded_bytes']) >= minimum
        checks.append('actual authenticated Controller/Agent usage frames and isolated per-entry active bytes; no raw records/history')
        stream_a.close()
        value = query(sub_a, 'closed_a')
        assert value['totals']['active_connections'] == '0'
        value = query(sub_b, 'retained_b')
        assert value['totals']['active_connections'] == '1'
        stream_b.close()
        value = query(sub_b, 'closed_b')
        assert value['totals']['active_connections'] == '0'
        checks.append('A closes independently, B remains active; all closed returns current zero without historical total')
        node['process'].stop()
        lib.wait_for(lambda: run.http.api('GET', '/api/v1/nodes/' + node['id'])['control'] != 'online')
        offline = query(sub_b, 'offline_b')
        assert offline['state'] == 'unavailable' and offline['totals'] is None and offline['entries'][0]['active_connections'] is None and offline['entries'][0]['reason'] == 'offline'
        checks.append('real disconnected Agent is unavailable/null rather than zero')
        status = 'passed'
    finally:
        for stream in streams:
            with contextlib.suppress(OSError):
                stream.close()
        run.close()
        for server in (echo, target):
            server.shutdown(); server.server_close()
        if hasattr(run, 'reality'):
            run.reality.shutdown(); run.reality.server_close()
        result = dict(status=status, seconds=round(time.monotonic()-started, 3), checks=checks, proof=proof, snapshots=snapshots,
            binaries={role: dict(path=str(getattr(a, role).resolve()), sha256=sha(getattr(a, role))) for role in ('controller', 'agent', 'mihomo')},
            all_test_processes_stopped=all(p.p.poll() is not None for p in run.processes),
            boundary='new private namespace/state and normal CLI/API; one-hop SS2022 TCP smoke, actual multihop separately in Go Runtime; no service installation/full DNS/T04/UI-browser claim')
        lib.write(a.run / 'result.json', result)
        print(json.dumps(result, indent=2))

if __name__ == '__main__':
    main()
