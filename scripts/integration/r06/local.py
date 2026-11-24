#!/usr/bin/env python3
"""R06 ordinary dual-CLI, real SQLite/AEAD/mTLS/worker/Mihomo loopback proof.

Independent private roots, exact owned processes, no SQL or host networking.
Retains failures and scans actual generated secrets before exporting evidence.
"""
import argparse
import base64
import contextlib
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import secrets
import socket
import struct
import threading
import time

ROOT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location('r03', ROOT/'scripts/integration/r03/local.py')
r03 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(r03)
lib = r03.lib

class CapturedHTTP(lib.HTTP):
    def __init__(self, *args):
        super().__init__(*args)
        self.secrets = set()
    def raw(self, *args, **kwargs):
        result = super().raw(*args, **kwargs)
        self.secrets.update(c.value for c in self.jar)
        if self.csrf: self.secrets.add(self.csrf)
        # Capture the CSRF returned by the first session read, too.
        with contextlib.suppress(ValueError, AttributeError):
            value = json.loads(result[0]).get('csrf_token')
            if value: self.secrets.add(value)
        return result
lib.HTTP = CapturedHTTP

class LongEcho(lib.socketserver.BaseRequestHandler):
    def handle(self):
        self.request.settimeout(180)
        with contextlib.suppress(OSError):
            while data := self.request.recv(512): self.request.sendall(data)

class Run(r03.Run):
    def __init__(self, *args):
        super().__init__(*args)
        self.routes, self.subscriptions = {}, {}
        self.pool_call, self.first_pool = 0, None
        self.rebinds = []
    def launch(self, binary, cfg, label):
        value = json.loads(cfg.read_text()); value['log_level'] = 'info'; lib.write(cfg, value)
        return super().launch(binary, cfg, label)
    def close(self):
        super().close()
        for node in self.agents:
            with socket.socket(socket.AF_UNIX) as sock:
                sock.settimeout(1)
                try: sock.connect(str(Path(node['cfg']['state_dir'])/'runtime/api/m.sock'))
                except (FileNotFoundError, ConnectionRefusedError): continue
                raise AssertionError('owned runtime socket survived normal stop-runtime')
    def pool(self):
        # The first node's SS TCP and Hy2 UDP deliberately share the number.
        call = self.pool_call
        self.pool_call += 1
        if call == 3: return self.first_pool
        result = super().pool()
        if call == 0: self.first_pool = result
        return result
    def route(self, *args, **kwargs):
        result = super().route(*args, **kwargs)
        self.routes[result['id']] = result
        return result
    def subscribe(self, *args, **kwargs):
        result = super().subscribe(*args, **kwargs)
        self.subscriptions[result[0]['id']] = result[0]
        return result
    def delete(self, sub):
        current = self.http.api('GET', '/api/v1/subscriptions/'+sub['id'])
        body = dict(expected_revision=current['revision'], idempotency_key=lib.ident('delete'))
        if not current['revoked_at']:
            self.http.api('DELETE', '/api/v1/subscriptions/'+sub['id'], body)
        def done():
            v = self.http.api('GET', '/api/v1/subscriptions/'+sub['id'])
            return v if all(o['cleanup'] == 'confirmed' for o in v['operations']) else None
        lib.wait_for(done, 90)
        # Exact same request is idempotent after real confirmation.
        if not current['revoked_at']:
            self.http.api('DELETE', '/api/v1/subscriptions/'+sub['id'], body)
    def archive(self, route):
        current = self.http.api('GET', '/api/v1/routes/'+route['id'])
        self.http.api('DELETE', '/api/v1/routes/'+route['id'], dict(expected_revision=current['pin']['revision'], idempotency_key=lib.ident('archive')))
    def cleanup(self, value, route):
        self.delete(value)
        self.archive(route)
    def owned_ports(self, node):
        with socket.socket(socket.AF_UNIX) as sock:
            sock.connect(str(Path(node['cfg']['state_dir'])/'runtime/api/m.sock'))
            pid, _, _ = struct.unpack('3i', sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
        proc = Path('/proc')/str(pid)
        start = (proc/'stat').read_text().split()[21]
        assert (proc/'exe').resolve() == self.mihomo
        argv = (proc/'cmdline').read_bytes().split(b'\0')
        assert any(a.startswith(str(Path(node['cfg']['state_dir'])/'runtime').encode()) for a in argv)
        inodes = set()
        for p in (proc/'fd').iterdir():
            with contextlib.suppress(FileNotFoundError):
                value = os.readlink(p)
                if value.startswith('socket:['): inodes.add(value[8:-1])
        pool = {p for s in node['sockets'] for p in range(s['pool_first'], s['pool_last']+1)}
        ports = set()
        for table in ('tcp', 'tcp6'):
            for row in (proc/'net'/table).read_text().splitlines()[1:]:
                columns = row.split()
                port = int(columns[1].split(':')[1], 16)
                if columns[9] in inodes and columns[3] == '0A' and port in pool: ports.add(port)
        assert (proc/'stat').read_text().split()[21] == start
        return ports
    def free_ports(self, ports):
        held = []
        try:
            for number in ports:
                s = socket.socket(); s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                held.append(s); s.bind(('127.0.0.1', number)); s.listen(1)
            return True
        except OSError: return False
        finally:
            for s in held: s.close()
    def free(self, node):
        held = []
        try:
            numbers = sorted({p for s in node['sockets'] for p in range(s['pool_first'], s['pool_last']+1)})
            for number in numbers:
                for kind in (socket.SOCK_STREAM, socket.SOCK_DGRAM):
                    sock = socket.socket(socket.AF_INET, kind)
                    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                    held.append(sock)
                    sock.bind(('127.0.0.1', number))
                    if kind == socket.SOCK_STREAM: sock.listen(1)
            return True
        except OSError:
            return False
        finally:
            for sock in held: sock.close()
    def stream(self, client):
        config = json.loads(Path(client.p.args[-1]).read_text())
        s = socket.create_connection(('127.0.0.1', config['mixed-port']), timeout=3)
        s.sendall(('CONNECT '+self.echo+' HTTP/1.1\r\nHost: '+self.echo+'\r\n\r\n').encode())
        header = b''
        while b'\r\n\r\n' not in header:
            b = s.recv(1)
            assert b and len(header) < 4096
            header += b
        assert b' 200 ' in header
        return s
    def echo_stream(self, s):
        value = os.urandom(64)
        s.sendall(value)
        got = b''
        while len(got) < len(value):
            b = s.recv(len(value)-len(got)); assert b
            got += b
        assert got == value
    def scenario(self):
        self.start_controller(); self.business_materials()
        nodes = [self.node(), self.node(('ss2022',)), self.node(('ss2022',))]
        profile = self.profile()
        # Prefix preserves published routes while deleting their subscriptions.
        for index in range(4):
            route = self.route([nodes[0]], index)
            sub, _, cfg = self.subscribe(route, profile)
            client, _ = self.client(cfg)
            client.stop()
            if index < 3: self.delete(sub)
            else: hy_port = cfg['proxies'][0]['port']
        assert hy_port == nodes[0]['sockets'][0]['pool_first']
        self.record('four_protocol_published_prefix_retained')
        # Existing Hy2 UDP at this number stays live while HTTP over SS TCP binds.
        self.egress_case(nodes[0], profile, 'http', False)
        self.record('existing_hy2_udp_and_http_ss_tcp_same_number_forwarded')
        self.egress_case(nodes[0], profile, 'socks5', True)
        two = self.route(nodes[:2])
        two_sub, _, two_cfg = self.subscribe(two, profile)
        self.client(two_cfg)
        policy = self.default_policy(nodes[-1])
        route = self.route(nodes, policy=policy)
        shared = self.route(nodes, policy=policy)
        a, _, ca = self.subscribe(route, profile)
        b, _, cb = self.subscribe(shared, profile)
        pa, ra = self.client(ca); pb, rb = self.client(cb)
        old = [self.owned_ports(n) for n in nodes[1:]]
        assert list(map(len, old)) == [2, 1], "same full suffix allocated another internal listener"
        self.record("two_routes_same_full_suffix_share_one_owned_listener")
        retained = self.stream(pb)
        self.echo_stream(retained)
        # New full policy Pin must publish and reach the original third download.
        p = self.http.api('GET', '/api/v1/egress-policies/'+policy['id'])
        updated = self.http.api('PATCH', '/api/v1/egress-policies/'+policy['id'], dict(expected_revision=policy['revision'], idempotency_key=lib.ident('policy-edit'), name=p['name'], node_id=p['node_id'], dns=p['dns'], targets=p['targets'], rules=p['rules']))['pin']
        assert updated['revision'] == policy['revision']+1
        alternate = self.route(nodes, policy=updated)
        c, _, cc = self.subscribe(alternate, profile)
        pc, rc = self.client(cc)
        forked = [self.owned_ports(n) for n in nodes[1:]]
        assert all(a < b and len(b-a) == 1 for a, b in zip(old, forked))
        self.record('new_policy_full_pin_third_subscription_download_forwarded')
        pc.stop(); self.delete(c); self.archive(alternate)
        lib.wait_for(lambda: all(self.free_ports(b-a) for a, b in zip(old, forked)), 90)
        self.echo_stream(retained); ra(); rb()
        pa.stop(); self.delete(a); self.archive(route)
        self.echo_stream(retained); rb()
        self.record('new_pin_cleanup_and_one_shared_reference_removal_preserve_other_stream')
        retained.close()
        # Keep published two/three-hop and prefix history before full lifecycle.
        self.lifecycle(shared, two, profile)
        self.restart_case(nodes[0], profile)
        for sub in self.subscriptions.values(): self.delete(sub)
        for route in reversed(list(self.routes.values())): self.archive(route)
        for node in nodes:
            start = time.monotonic()
            lib.wait_for(lambda n=node: self.free(n), 90)
            self.rebinds.append(dict(node_id=node['id'], elapsed_seconds=round(time.monotonic()-start, 3)))
        self.record('all_references_cleanup_confirmed_and_all_three_node_pools_rebound_live')
        # A normal process restart may recover the exact previous artifact but
        # permanent tombstones must keep every retired listener absent.
        for node in nodes:
            node['process'].stop()
            node['process'] = self.launch(self.agent, node['path'], 'after-cleanup-'+node['id'])
            lib.wait_for(lambda n=node: self.http.api('GET', '/api/v1/nodes/'+n['id'])['control'] == 'online', 40)
            assert not self.owned_ports(node)
            assert self.free(node)
        self.record('normal_agent_restart_after_cleanup_does_not_resurrect_ports')

def scan(run, output=None):
    values = set(run.urls+run.passwords+[u.rsplit('/', 1)[-1] for u in run.urls])
    values.update(run.http.secrets)
    for path in run.root.rglob('*.pem'): values.add(path.read_text())
    patterns = set()
    for value in values:
        if len(value) < 8: continue
        raw = value.encode()
        patterns.update((raw, json.dumps(value).encode()[1:-1], base64.b64encode(raw), base64.urlsafe_b64encode(raw), base64.urlsafe_b64encode(raw).rstrip(b'='), raw.hex().encode()))
    files = list(run.root.rglob('*.log'))
    for path in files:
        raw = path.read_bytes()
        assert not any(p in raw for p in patterns), 'generated secret matched a private log'
    lib.write(output or run.root/'scan-patterns.json', [base64.b64encode(p).decode() for p in sorted(patterns)])
    return dict(log_files=len(files), patterns=len(patterns), findings=0)

def main():
    p = argparse.ArgumentParser()
    for flag in ('controller', 'agent', 'mihomo', 'private-root', 'evidence'): p.add_argument('--'+flag, type=Path, required=True)
    args = p.parse_args()
    assert hashlib.sha256(args.mihomo.read_bytes()).hexdigest() == lib.LOCKED_SHA
    root = args.private_root.resolve()
    assert not root.exists() and root.is_relative_to(ROOT/'.local/r06')
    root.mkdir(mode=0o700)
    source = root/'source'; source.mkdir(mode=0o700)
    for name, path in [('r06-local.py', Path(__file__)), ('r03-local.py', ROOT/'scripts/integration/r03/local.py'), ('i03c-local.py', ROOT/'scripts/integration/i03c/local.py')]: lib.write(source/name, path.read_bytes())
    run = Run(root, args.controller.resolve(), args.agent.resolve(), args.mihomo.resolve())
    target = lib.http.server.ThreadingHTTPServer(('127.0.0.1', 0), lib.Target); run.target = target
    echo = lib.TCP(('127.0.0.1', 0), LongEcho)
    run.echo = '127.0.0.1:%d'%echo.server_address[1]
    run.proxies = {}
    for kind, handler in [('http', lib.HTTPProxy), ('socks5', lib.SOCKSProxy)]:
        proxy = lib.TCP(('127.0.0.1', 0), r03.counted(handler))
        proxy.username = 'local'; proxy.password = secrets.token_urlsafe(24)
        proxy.canary = run.echo; proxy.target_port = target.server_address[1]
        proxy.stats = dict(accepted=0, rejected=0); proxy.stats_lock = threading.Lock()
        run.proxies[kind] = proxy; run.passwords.append(proxy.password)
    servers = [target, echo, *run.proxies.values()]
    for server in servers: threading.Thread(target=server.serve_forever, daemon=True).start()
    result = dict(result='fail', checks=run.evidence, binary_sha256={k:hashlib.sha256(getattr(args,k).read_bytes()).hexdigest() for k in ('controller','agent','mihomo')}, versions={k:json.loads(lib.subprocess.check_output([str(getattr(args,k).resolve()),'version'])) for k in ('controller','agent')})
    try:
        run.scenario()
        result.update(result='pass', rebinds=run.rebinds)
    finally:
        run.close()
        assert all(p.p.poll() is not None for p in run.processes), "owned CLI/client process survived close"
        for server in servers:
            with contextlib.suppress(Exception): server.shutdown(); server.server_close()
        if hasattr(run, 'reality'): run.reality.shutdown(); run.reality.server_close()
        result.update(scan=scan(run), tool_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(), mihomo_sha256=lib.LOCKED_SHA)
        lib.write(args.evidence, result)

if __name__ == '__main__':
    main()
