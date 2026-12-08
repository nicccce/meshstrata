"""Reuse ordinary production CLI/route/subscription fixtures, with owned observation only."""
import contextlib
import hashlib
import http.server
import importlib.util
import json
import os
from pathlib import Path
import re
import signal
import socket
import subprocess
import threading
import time
import urllib.error
import urllib.request
import ssl

ROOT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location('usage_q1a', ROOT / 'scripts/integration/i04q1a/local.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
lib = module.lib


class TraceReads:
    """Never persist raw syscall buffers (which can contain the local API bearer key)."""
    def __init__(self):
        self.rows = []
        self.lock = threading.Lock()

    def add(self, node, timestamp):
        with self.lock:
            self.rows.append(dict(node=node, at=timestamp, endpoint='/connections'))

    def snapshot(self):
        with self.lock:
            return list(self.rows)


class Traced:
    def __init__(self, binary, cfg, log, recorder, node):
        self.binary, self.node, self.recorder = Path(binary), node, recorder
        self.file = log.open('wb')
        self.actual_pid = None
        self.p = subprocess.Popen(
            ['strace', '-f', '-qq', '-ttt', '-s', '32', '-e', 'trace=write,writev,sendto,sendmsg',
             str(binary), 'run', '-config', str(cfg)],
            stdout=self.file, stderr=subprocess.PIPE, start_new_session=True,
        )
        self.reader = threading.Thread(target=self.consume, daemon=True)
        self.reader.start()
        def child():
            path = Path('/proc', str(self.p.pid), 'task', str(self.p.pid), 'children')
            for pid in path.read_text().split():
                with contextlib.suppress(OSError):
                    if Path(os.readlink('/proc/' + pid + '/exe')) == self.binary:
                        return int(pid)
        self.actual_pid = lib.wait_for(child, 15)
        self.start = Path('/proc', str(self.actual_pid), 'stat').read_text().rsplit(')', 1)[1].split()[19]

    def consume(self):
        for line in self.p.stderr:
            if b'"GET /connections HTTP/1.1' not in line:
                continue
            match = re.search(rb'(\d{10}\.\d+)', line)
            prefix = re.search(rb'(?:\[pid\s+)?(\d+)\]?\s+\d{10}\.\d+', line)
            if not match or not self.actual_pid:
                continue
            tid = int(prefix[1]) if prefix else self.actual_pid
            try:
                status = Path('/proc', str(tid), 'status').read_text()
                tgid = int(re.search(r'^Tgid:\s+(\d+)', status, re.M)[1])
            except (OSError, TypeError):
                continue
            if tgid == self.actual_pid:
                self.recorder.add(self.node, float(match[1]))
            # All raw line bytes are discarded here, never logged or returned.

    def stop(self):
        if self.actual_pid:
            path = Path('/proc', str(self.actual_pid))
            with contextlib.suppress(FileNotFoundError, ProcessLookupError):
                assert (path / 'stat').read_text().rsplit(')', 1)[1].split()[19] == self.start
                os.kill(self.actual_pid, signal.SIGTERM)
                for _ in range(140):
                    if not path.exists() or (path / 'stat').read_text().rsplit(')', 1)[1].split()[0] == 'Z':
                        break
                    time.sleep(0.1)
        if self.p.poll() is None:
            self.p.terminate()
            try:
                self.p.wait(5)
            except subprocess.TimeoutExpired:
                self.p.kill()
                self.p.wait(5)
        self.reader.join(2)
        self.file.close()


def make(inputs, out, recorder):
    class Run(lib.Run):
        def launch(self, binary, cfg, label):
            if Path(binary) == self.agent:
                node = json.loads(Path(cfg).read_text())['control']['node_id']
                process = Traced(binary, cfg, self.root / (label + '.log'), recorder, node)
            else:
                process = lib.Owned([binary, 'run', '-config', cfg], self.root / (label + '.log'),
                                    start_new_session=True)
            self.processes.append(process)
            return process

        def start_controller(self):
            super().start_controller()
            self.cp.stop()
            tls = self.root / 'browser-tls'
            tls.mkdir(mode=0o700)
            (tls / 'extensions.cnf').write_text(
                'subjectAltName=IP:127.0.0.1\nbasicConstraints=critical,CA:FALSE\n'
                'keyUsage=critical,digitalSignature\nextendedKeyUsage=serverAuth\n')
            commands = [
                ['req', '-x509', '-newkey', 'ec', '-pkeyopt', 'ec_paramgen_curve:P-256', '-nodes',
                 '-keyout', tls / 'ca.key', '-out', tls / 'ca.pem', '-days', '2', '-subj', '/CN=Usage owned test CA',
                 '-addext', 'basicConstraints=critical,CA:TRUE', '-addext', 'keyUsage=critical,keyCertSign,cRLSign'],
                ['req', '-new', '-newkey', 'ec', '-pkeyopt', 'ec_paramgen_curve:P-256', '-nodes',
                 '-keyout', tls / 'web.key', '-out', tls / 'web.csr', '-subj', '/CN=127.0.0.1'],
                ['x509', '-req', '-in', tls / 'web.csr', '-CA', tls / 'ca.pem', '-CAkey', tls / 'ca.key',
                 '-CAcreateserial', '-out', tls / 'web.pem', '-days', '2', '-extfile', tls / 'extensions.cnf'],
            ]
            for command in commands:
                assert subprocess.run(['openssl', *map(str, command)], capture_output=True, timeout=15).returncode == 0
            cfg = json.loads(self.ccfg.read_text())
            upstream_port = lib.port()
            backend_origin = 'https://127.0.0.1:' + str(upstream_port)
            cfg['listen_address'] = '127.0.0.1:' + str(upstream_port)
            cfg['secure'].update(tls_cert_file=str(tls / 'web.pem'), tls_key_file=str(tls / 'web.key'),
                                 web_ca_file=str(tls / 'ca.pem'))
            lib.write(self.ccfg, cfg)
            self.cp = self.launch(self.controller, self.ccfg, 'controller-browser')
            backend = lib.HTTP(backend_origin, tls / 'ca.pem')
            lib.wait_for(lambda: backend.raw('GET', '/readyz', authenticated=False)[2] == 200, 25)
            body, _, _ = backend.raw('GET', '/', authenticated=False)
            embedded = hashlib.sha256(body).hexdigest() == inputs['index_sha256']
            self.frontend_mode = 'embedded_HTTPS_passthrough' if embedded else 'compiled_static_HTTPS_real_API_proxy'
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}),
                urllib.request.HTTPSHandler(context=ssl.create_default_context(cafile=str(tls / 'ca.pem'))))
            dist = Path(inputs['dist'])

            class Proxy(http.server.BaseHTTPRequestHandler):
                def log_message(self, *args):
                    pass

                def handle_request(self):
                    path = self.path.split('?', 1)[0]
                    if not embedded and not (path.startswith('/api/') or path in ('/readyz', '/healthz')):
                        name = 'index.html' if path == '/' else path.lstrip('/')
                        if name not in inputs['assets']:
                            self.send_error(404)
                            return
                        body = (dist / name).read_bytes()
                        assert hashlib.sha256(body).hexdigest() == inputs['assets'][name]
                        code, headers = 200, {'Content-Type': 'application/javascript' if name.endswith('.js')
                                             else 'text/css' if name.endswith('.css') else 'text/html'}
                    else:
                        size = int(self.headers.get('Content-Length', '0'))
                        assert size <= 1 << 20
                        raw = self.rfile.read(size) if size else None
                        headers = {k: v for k, v in self.headers.items()
                                   if k.lower() not in ('content-length', 'connection', 'accept-encoding')}
                        request = urllib.request.Request(backend_origin + self.path, data=raw,
                                                         headers=headers, method=self.command)
                        try:
                            reply = opener.open(request, timeout=20)
                        except urllib.error.HTTPError as error:
                            reply = error
                        with reply:
                            body, code, headers = reply.read(), reply.status, dict(reply.headers.items())
                    self.send_response(code)
                    for key, value in headers.items():
                        if key.lower() not in ('content-length', 'connection', 'transfer-encoding', 'server', 'date'):
                            self.send_header(key, value)
                    self.send_header('Content-Length', str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)

                do_GET = do_POST = do_DELETE = do_PUT = handle_request

            server = http.server.ThreadingHTTPServer(('127.0.0.1', int(self.origin.rsplit(':', 1)[1])), Proxy)
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.load_cert_chain(tls / 'web.pem', tls / 'web.key')
            server.socket = context.wrap_socket(server.socket, server_side=True)
            threading.Thread(target=server.serve_forever, daemon=True).start()
            self.proxy_server = server
            self.http = lib.HTTP(self.origin, tls / 'ca.pem')
            self.login()

    return Run(out, Path(inputs['roles']['controller']['path']), Path(inputs['roles']['agent']['path']),
               Path(inputs['mihomo']))
