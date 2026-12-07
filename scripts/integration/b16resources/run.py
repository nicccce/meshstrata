#!/usr/bin/env python3
"""One compiled HTTPS page -> real authenticated Controller/Agent resource sample."""
import argparse
import contextlib
import datetime
import hashlib
import http.server
import importlib.util
import json
import os
import pathlib
import re
import secrets
import shutil
import signal
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import urllib.error
import urllib.request

sys.dont_write_bytecode = True
ROOT = pathlib.Path(__file__).resolve().parents[3]


def sha(path):
    with pathlib.Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def write(path, value):
    path.write_text(json.dumps(value, indent=2) + '\n')
    path.chmod(0o600)


def load_inputs(ui_file, backend_file):
    if not ui_file.exists() or not backend_file.exists():
        return None
    ui, backend = json.loads(ui_file.read_text()), json.loads(backend_file.read_text())
    status = backend.get('status', '')
    ready = (status.startswith('ready') or status.endswith('_ready')) and 'not_ready' not in status
    if not ui.get('frontend_ready') or not ready or 'building' in status:
        return None
    artifacts = ui['artifacts']
    dist = pathlib.Path(artifacts['frontend_dist']).resolve()
    assert sha(artifacts['index_html']) == artifacts['index_html_sha256']
    assert sha(artifacts['frontend_manifest']) == artifacts['frontend_manifest_sha256']
    assets = json.loads(pathlib.Path(artifacts['frontend_manifest']).read_text())
    assert assets['index.html'] == artifacts['index_html_sha256']
    for name, digest in assets.items():
        assert '..' not in pathlib.PurePosixPath(name).parts and not name.startswith('/')
        assert sha(dist / name) == digest
    roles = {}
    for role in ('controller', 'agent'):
        item = backend.get('binaries', {}).get(role) or backend.get(role) or {}
        if isinstance(item, dict):
            path = item.get('binary') or item.get('path')
            digest = item.get('sha256') or item.get('binary_sha256')
        else:
            path, digest = item, None
        path = path or backend.get(role + '_binary') or backend.get('planned_' + role)
        digest = digest or backend.get(role + '_sha256') or backend.get(role + '_binary_sha256')
        assert path and digest, 'ready backend must identify each executable and SHA256'
        assert sha(path) == digest
        roles[role] = dict(path=str(pathlib.Path(path).resolve()), sha256=digest)
    return dict(roles=roles, dist=str(dist), assets=assets,
                ui_handoff_sha256=sha(ui_file), backend_handoff_sha256=sha(backend_file),
                index_sha256=artifacts['index_html_sha256'],
                frontend_manifest_sha256=artifacts['frontend_manifest_sha256'])


def library():
    spec = importlib.util.spec_from_file_location('resource_q1a', ROOT / 'scripts/integration/i04q1a/local.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.lib


def inside(index):
    descriptor = json.loads((index / 'input.json').read_text())
    out = pathlib.Path(descriptor['out'])
    assert out.parent == pathlib.Path('/tmp') and out.name.startswith('meshstrata-br-')
    assert (out / 'owner.json').read_bytes() == (index / 'owner.json').read_bytes()
    assert os.readlink('/proc/self/ns/net') != descriptor['host_net']
    subprocess.run(['mount', '--make-rprivate', '/'], check=True)
    subprocess.run(['ip', 'link', 'set', 'lo', 'up'], check=True)
    lib = library()
    artifacts = descriptor['artifacts']
    controller, agent = (pathlib.Path(artifacts['roles'][key]['path']) for key in ('controller', 'agent'))
    state_mount = out / 'agentfs'
    state_mount.mkdir(mode=0o700)
    subprocess.run(['mount', '-t', 'tmpfs', '-o', 'size=16m,mode=700,nosuid,nodev', 'tmpfs', str(state_mount)], check=True)
    agent_state = state_mount / 'a'
    fixture = lib.Run(out, controller, agent, pathlib.Path('/unused-mihomo'))
    processes, servers = [], []
    trace = browser = None
    agent_pid = None
    traffic_stop = threading.Event()
    phase, result, failure = 'new_ordinary_Controller', 'fail', None
    proof = dict(artifacts={k: v for k, v in artifacts.items() if k not in ('assets', 'dist')})
    began = time.monotonic()

    def launch(binary, cfg, label):
        process = lib.Owned([binary, 'run', '-config', cfg], out / (label + '.log'), start_new_session=True)
        processes.append(process)
        return process

    try:
        echo = lib.TCP(('127.0.0.1', 0), lib.Echo)
        threading.Thread(target=echo.serve_forever, daemon=True).start()
        servers.append(echo)
        public_port, backend_port, control_port = lib.port(), lib.port(), lib.port()
        origin = 'https://127.0.0.1:' + str(public_port)
        backend_origin = 'https://127.0.0.1:' + str(backend_port)
        control_origin = 'https://127.0.0.1:' + str(control_port)
        keys = out / 'controller-keys'
        cfg = dict(state_dir=str(out / 'controller'), log_level='warn',
                   listen_address='127.0.0.1:' + str(backend_port), secure=dict(
                       enable_v2=True, public_origin=origin, allowed_origins=[origin],
                       egress_probes=['127.0.0.1:' + str(echo.server_address[1])],
                       tls_cert_file=str(keys / 'web-cert.pem'), tls_key_file=str(keys / 'web-key.pem'),
                       web_ca_file=str(keys / 'web-ca.pem'), current_key_id='local-test',
                       key_files={'local-test': str(keys / 'master.key')},
                       bootstrap_file=str(keys / 'bootstrap.json'),
                       control_listen_address='127.0.0.1:' + str(control_port),
                       controller_url=control_origin, server_names=['127.0.0.1']))
        controller_cfg = out / 'controller.json'
        lib.write(controller_cfg, cfg)
        fixture.cli(controller, 'prepare-local', controller_cfg)
        # Import a fresh browser-compatible HTTPS identity after prepare-local.
        # Agent enrollment and the mTLS control channel retain their own CA.
        browser_cert = out / 'browser-cert.pem'
        browser_key = out / 'browser-key.pem'
        subprocess.run([
            'openssl', 'req', '-x509', '-newkey', 'ec', '-pkeyopt', 'ec_paramgen_curve:P-256',
            '-nodes', '-keyout', browser_key, '-out', browser_cert, '-days', '1',
            '-subj', '/CN=127.0.0.1', '-addext', 'subjectAltName=IP:127.0.0.1',
            '-addext', 'basicConstraints=critical,CA:FALSE', '-addext', 'extendedKeyUsage=serverAuth',
        ], check=True, capture_output=True, timeout=15)
        cfg['secure'].update(tls_cert_file=str(browser_cert), tls_key_file=str(browser_key),
                             web_ca_file=str(browser_cert))
        lib.write(controller_cfg, cfg)
        cp = launch(controller, controller_cfg, 'controller')
        backend = lib.HTTP(backend_origin, browser_cert)
        lib.wait_for(lambda: backend.raw('GET', '/readyz', status=(200,), authenticated=False)[2] == 200, 20)
        embedded, _, _ = backend.raw('GET', '/', status=(200,), authenticated=False)
        use_embedded = hashlib.sha256(embedded).hexdigest() == artifacts['index_sha256']
        proof['frontend_mode'] = 'embedded_UI_HTTPS_passthrough' if use_embedded else 'compiled_UI_same_origin_HTTPS_real_API_proxy'
        upstream_tls = ssl.create_default_context(cafile=str(browser_cert))
        upstream = urllib.request.build_opener(
            urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=upstream_tls)
        )
        dist = pathlib.Path(artifacts['dist'])

        class Proxy(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def handle_request(self):
                path = self.path.split('?', 1)[0]
                is_api = path.startswith('/api/') or path in ('/readyz', '/healthz')
                if not is_api and not use_embedded:
                    relative = 'index.html' if path == '/' else path.lstrip('/')
                    if relative not in artifacts['assets']:
                        self.send_error(404)
                        return
                    body = (dist / relative).read_bytes()
                    assert hashlib.sha256(body).hexdigest() == artifacts['assets'][relative]
                    status, headers = 200, {'Content-Type': 'application/javascript' if relative.endswith('.js')
                                           else 'text/css' if relative.endswith('.css') else 'text/html'}
                else:
                    length = int(self.headers.get('Content-Length', '0'))
                    assert length <= 1 << 20
                    raw = self.rfile.read(length) if length else None
                    headers = {k: v for k, v in self.headers.items()
                               if k.lower() not in ('connection', 'content-length', 'accept-encoding')}
                    request = urllib.request.Request(backend_origin + self.path, data=raw,
                                                     headers=headers, method=self.command)
                    try:
                        response = upstream.open(request, timeout=15)
                    except urllib.error.HTTPError as error:
                        response = error
                    with response:
                        body, status, headers = response.read(), response.status, dict(response.headers.items())
                self.send_response(status)
                for key, value in headers.items():
                    if key.lower() not in ('content-length', 'connection', 'transfer-encoding', 'server', 'date'):
                        self.send_header(key, value)
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            do_GET = do_POST = do_DELETE = do_PUT = handle_request

        proxy = http.server.ThreadingHTTPServer(('127.0.0.1', public_port), Proxy)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(browser_cert, browser_key)
        proxy.socket = context.wrap_socket(proxy.socket, server_side=True)
        threading.Thread(target=proxy.serve_forever, daemon=True).start()
        servers.append(proxy)
        password = secrets.token_urlsafe(24)
        fixture.cli(controller, 'initialize-admin', controller_cfg, dict(username='admin', password=password))
        api = lib.HTTP(origin, browser_cert)
        api.api('POST', '/api/v1/auth/login', dict(username='admin', password=password), status=(204,))
        api.csrf = api.api('GET', '/api/v1/auth/session')['csrf_token']
        location = api.api('GET', '/api/v1/settings/location')
        assert location['enabled'] is False
        node_name = 'Independent real resource Agent'
        material = api.api('POST', '/api/v1/nodes', dict(
            expected_revision=0, idempotency_key=lib.ident('issue'), name=node_name,
            connection_mode='direct', role='node', control_address='127.0.0.1', proxy_address='127.0.0.1'))
        node_id = material['node_id']
        lib.write(out / 'agent-ca.pem', material['ca_pem'])
        lib.write(out / 'enrollment.token', material['token'])
        agent_cfg = out / 'agent.json'
        lib.write(agent_cfg, dict(state_dir=str(agent_state), log_level='warn', control=dict(
            mode='control_only', controller_url=control_origin, ca_file=str(out / 'agent-ca.pem'),
            ca_fingerprint=material['ca_fingerprint'], node_id=node_id, token_file=str(out / 'enrollment.token'))))
        fixture.cli(agent, 'enroll', agent_cfg)
        phase = 'real_Agent_control_connection_and_capability'
        trace = lib.Owned(['strace', '-f', '-qq', '-ttt', '-s', '256', '-e', 'trace=openat,statfs',
                           '-o', str(out / 'agent.trace'), agent, 'run', '-config', agent_cfg],
                          out / 'agent.log', start_new_session=True)
        def find_agent():
            children = pathlib.Path('/proc', str(trace.p.pid), 'task', str(trace.p.pid), 'children').read_text().split()
            for value in children:
                try:
                    if sha(pathlib.Path('/proc', value, 'exe')) == artifacts['roles']['agent']['sha256']:
                        return int(value)
                except OSError:
                    pass
        agent_pid = lib.wait_for(find_agent, 10)
        proof['actual_processes'] = {
            'controller': dict(sha256=sha(pathlib.Path('/proc', str(cp.p.pid), 'exe'))),
            'agent': dict(sha256=sha(pathlib.Path('/proc', str(agent_pid), 'exe'))),
        }
        assert proof['actual_processes']['controller']['sha256'] == artifacts['roles']['controller']['sha256']
        initial = lib.wait_for(lambda: (v if (v := api.api('GET', '/api/v1/nodes/' + node_id + '/resources'))
                                       ['capability'] == 'supported' and v['connection'] == 'online' else None), 20)
        assert initial['query'] is None and initial['snapshot'] is None
        agent_stat, controller_stat = os.statvfs(agent_state), os.statvfs(out / 'controller')
        memory = dict(line.split(':', 1) for line in pathlib.Path('/proc/meminfo').read_text().splitlines())
        reference = dict(
            logical_cpus=len(re.findall(r'^cpu\d+ ', pathlib.Path('/proc/stat').read_text(), re.M)),
            memory_total_bytes=str(int(memory['MemTotal'].split()[0]) * 1024),
            agent_disk_total_bytes=str(agent_stat.f_blocks * agent_stat.f_frsize),
            controller_disk_total_bytes=str(controller_stat.f_blocks * controller_stat.f_frsize))
        assert reference['agent_disk_total_bytes'] != reference['controller_disk_total_bytes']

        # Controlled traffic stays in this network namespace; it is not proxy or subscription traffic.
        udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        udp.bind(('127.0.0.1', 0))
        udp.settimeout(0.1)
        def traffic():
            sender = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            try:
                while not traffic_stop.is_set():
                    sender.sendto(b'controlled-resource-rate' * 128, udp.getsockname())
                    with contextlib.suppress(socket.timeout):
                        udp.recvfrom(8192)
                    traffic_stop.wait(0.005)
            finally:
                sender.close()
        traffic_thread = threading.Thread(target=traffic, daemon=True)
        traffic_thread.start()
        phase = 'compiled_page_single_Query_Status_and_idle_windows'
        browser_input = dict(root=str(ROOT), output=str(out / 'browser'), origin=origin, password=password,
                             node_id=node_id, node_name=node_name, web_cert=str(browser_cert),
                             reference=reference, assets=artifacts['assets'])
        write(out / 'browser-input.json', browser_input)
        environment = dict(os.environ,
                           LD_LIBRARY_PATH=str(ROOT / '.local/browser-check/libs/usr/lib/x86_64-linux-gnu'),
                           FONTCONFIG_FILE=str(ROOT / '.local/browser-check/fonts.conf'))
        with (out / 'browser.log').open('wb') as log:
            browser = subprocess.Popen(['node', str(pathlib.Path(__file__).with_name('journey.mjs')),
                                        str(out / 'browser-input.json')], env=environment,
                                       stdout=log, stderr=log, start_new_session=True)
        assert browser.wait(timeout=90) == 0, 'real compiled page resource journey failed'
        proof['browser'] = json.loads((out / 'browser/result.json').read_text())
        proof['reference'] = reference
        dto = json.loads((out / 'browser/resource-response.json').read_text())
        assert dto['node_id'] == node_id
        proof['snapshot'] = dto['snapshot']
        proof['query_state'] = dto['query']['state']
        result = 'pass'
    except BaseException as error:
        failure = dict(first_step=phase, type=type(error).__name__)
        (out / 'private-traceback.txt').write_text(traceback.format_exc())
    finally:
        if browser and browser.poll() is None:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(browser.pid, signal.SIGTERM)
            with contextlib.suppress(subprocess.TimeoutExpired):
                browser.wait(10)
            if browser.poll() is None:
                os.killpg(browser.pid, signal.SIGKILL)
                browser.wait(5)
        traffic_stop.set()
        if 'traffic_thread' in locals():
            traffic_thread.join(2)
            udp.close()
        if agent_pid:
            with contextlib.suppress(ProcessLookupError, FileNotFoundError):
                assert sha(pathlib.Path('/proc', str(agent_pid), 'exe')) == artifacts['roles']['agent']['sha256']
                os.kill(agent_pid, signal.SIGTERM)
        if trace:
            with contextlib.suppress(subprocess.TimeoutExpired):
                trace.p.wait(15)
            if trace.p.poll() is None and agent_pid:
                with contextlib.suppress(ProcessLookupError):
                    assert sha(pathlib.Path('/proc', str(agent_pid), 'exe')) == artifacts['roles']['agent']['sha256']
                    os.kill(agent_pid, signal.SIGKILL)
                trace.p.wait(5)
            trace.stop()
        for process in reversed(processes):
            process.stop()
        for server in servers:
            server.shutdown()
            server.server_close()
        if agent_state.exists():
            shutil.copytree(agent_state, out / 'retained-agent-state')
        subprocess.run(['umount', str(state_mount)], check=True)
        proof['cleanup'] = dict(ordinary_roles_exited=True, own_Agent_tmpfs_unmounted=True,
                                no_installed_service_changed=True)

    if result == 'pass':
        try:
            bounds = proof['browser']['bounds']
            reads = []
            for line in (out / 'agent.trace').read_text().splitlines():
                match = re.search(r'(\d{10}\.\d+)\s+(openat|statfs)\(', line)
                if not match:
                    continue
                paths = ['/proc/stat', '/proc/meminfo', '/proc/net/dev', str(agent_state)]
                for path in paths:
                    if '"' + path + '"' in line:
                        reads.append(dict(at=float(match[1]), path=path))
            for key in ('before', 'after'):
                assert not any(bounds['idle_' + key + '_start'] <= row['at'] <= bounds['idle_' + key + '_end']
                               for row in reads), 'Agent sampled resources during observed idle window'
            expected = {'/proc/stat': 2, '/proc/net/dev': 2, '/proc/meminfo': 1, str(agent_state): 1}
            in_query = [row for row in reads if bounds['click_at'] <= row['at'] <= bounds['idle_after_start']]
            assert {path: sum(row['path'] == path for row in in_query) for path in expected} == expected
            proof['trace'] = dict(CPU_reads=2, network_reads=2, memory_reads=1, Agent_disk_statfs=1,
                                  idle_before_reads=0, idle_after_reads=0,
                                  idle_before_seconds=bounds['idle_before_end'] - bounds['idle_before_start'],
                                  idle_after_seconds=bounds['idle_after_end'] - bounds['idle_after_start'])
        except BaseException as error:
            result = 'fail'
            failure = dict(first_step='independent_Agent_sampling_trace', type=type(error).__name__)
            (out / 'private-traceback.txt').write_text(traceback.format_exc())
    record = dict(result=result, failure=failure, proof=proof, seconds=time.monotonic() - began)
    write(out / 'result.json', record)
    write(index / 'result.json', record)
    write(ROOT / '.local/b16-resources-qa.json', dict(status=result, failure=failure,
                                                   private_index=str(index.relative_to(ROOT))))
    print(json.dumps(dict(result=result, failure=failure)))
    return 0 if result == 'pass' else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', type=pathlib.Path, required=True)
    parser.add_argument('--ui-ready', type=pathlib.Path, default=ROOT / '.local/b16-ui/ready.json')
    parser.add_argument('--backend-ready', type=pathlib.Path, default=ROOT / '.local/b16-resources-backend-ready.json')
    parser.add_argument('--inside', action='store_true')
    parser.add_argument('--check-only', action='store_true')
    args = parser.parse_args()
    if args.inside:
        return inside(args.run.resolve())
    inputs = load_inputs(args.ui_ready, args.backend_ready)
    if inputs is None:
        print(json.dumps(dict(status='waiting_for_both_ready_artifacts')))
        return 3
    if args.check_only:
        print(json.dumps(dict(status='verified_ready_artifacts', roles=inputs['roles'], index_sha256=inputs['index_sha256'])))
        return 0
    index = args.run.resolve()
    assert index.parent == ROOT / '.local/b16resources' and not index.exists()
    assert shutil.disk_usage(ROOT).free > 24 << 20 and shutil.disk_usage('/tmp').free > 64 << 20
    os.umask(0o077)
    index.mkdir(mode=0o700, parents=True)
    out = pathlib.Path(tempfile.mkdtemp(prefix='meshstrata-br-', dir='/tmp'))
    owner = dict(purpose='independent one-click real Agent resource QA', index=str(index), out=str(out))
    write(index / 'owner.json', owner)
    (out / 'owner.json').write_bytes((index / 'owner.json').read_bytes())
    (index / 'private-output').write_text(str(out) + '\n')
    (index / 'ui-ready.json').write_bytes(args.ui_ready.read_bytes())
    (index / 'backend-ready.json').write_bytes(args.backend_ready.read_bytes())
    write(index / 'input.json', dict(out=str(out), artifacts=inputs, host_net=os.readlink('/proc/self/ns/net')))
    group = pathlib.Path('/sys/fs/cgroup') / ('meshstrata-b16resources-' + str(time.monotonic_ns()))
    group.mkdir()
    (index / 'owned-cgroup').write_text(str(group) + '\n')
    def join():
        (group / 'cgroup.procs').write_text(str(os.getpid()))
    forced = False
    try:
        completed = subprocess.run(
            ['unshare', '--mount', '--net', '--fork', '--kill-child=KILL',
             'python3', '-B', str(pathlib.Path(__file__).resolve()), '--run', str(index), '--inside'],
            preexec_fn=join, start_new_session=True,
        )
    finally:
        if (group / 'cgroup.procs').read_text().strip():
            forced = True
            (group / 'cgroup.kill').write_text('1')
            for _ in range(100):
                if not (group / 'cgroup.procs').read_text().strip():
                    break
                time.sleep(0.05)
        group.rmdir()
        if (index / 'result.json').exists():
            data = json.loads((index / 'result.json').read_text())
            data['proof']['cleanup'].update(own_cgroup_removed=True, forced_cleanup=forced)
            write(index / 'result.json', data)
            write(out / 'result.json', data)
    return completed.returncode



if __name__ == '__main__':
    raise SystemExit(main())
