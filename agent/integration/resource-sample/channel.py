#!/usr/bin/env python3
"""Real local Controller/Agent, ordinary auth/enrollment and resource frames.

Run in an owned unshare --net namespace; only loopback listeners/private paths.
--serve preserves a fresh ordinary fixture for UI QA until SIGINT/SIGTERM.
"""
import argparse
import contextlib
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location('ordinary', ROOT / 'scripts/integration/i03c/local.py')
lib = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lib)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run', required=True, type=Path)
    p.add_argument('--serve', action='store_true')
    a = p.parse_args()
    assert os.readlink('/proc/self/ns/net') != os.readlink('/proc/1/ns/net'), 'own network namespace required'
    os.umask(0o077)
    h = json.loads((ROOT / '.local/b16-resources-backend-ready.json').read_text())
    binaries = {key: Path(v['path']) for key, v in h['binaries'].items()}
    assert all(sha(binaries[key]) == h['binaries'][key]['sha256'] for key in binaries)
    root = a.run.resolve()
    assert not root.exists()
    root.mkdir(parents=True, mode=0o700)
    old_agent = ROOT / '.local/localrc-delivery/meshstrata-local-rc4/roles/node/meshstrata-agent'
    run = lib.Run(root, binaries['controller'], binaries['agent'], old_agent.parent / 'mihomo')
    run.echo = '127.0.0.1:19001'
    checks, proof = [], {}
    started = time.monotonic()
    stopped = []

    def node(binary, label):
        item = run.http.api('POST', '/api/v1/nodes', dict(expected_revision=0, idempotency_key=lib.ident('issue'),
            name=label, connection_mode='direct', role='node', control_address='127.0.0.1', proxy_address='127.0.0.1'))
        folder = root / label
        folder.mkdir(mode=0o700)
        lib.write(folder / 'ca.pem', item['ca_pem'])
        lib.write(folder / 'token', item['token'])
        config = folder / 'agent.json'
        lib.write(config, dict(state_dir=str(folder / 'state'), log_level='warn', control=dict(mode='control_only',
            controller_url=run.node_origin, ca_file=str(folder / 'ca.pem'), ca_fingerprint=item['ca_fingerprint'],
            node_id=item['node_id'], token_file=str(folder / 'token'))))
        run.cli(binary, 'enroll', config)
        proc = run.launch(binary, config, label)
        path = '/api/v1/nodes/' + item['node_id'] + '/resources'
        lib.wait_for(lambda: run.http.api('GET', path)['connection'] == 'online')
        return item['node_id'], path, proc

    def query(path, window=1000, expected=202, id=None):
        id = id or lib.ident('resq')
        return id, run.http.api('POST', path + '/query', dict(request_id=id, window_ms=window), status=(expected,))

    def current(path, id):
        return run.http.api('GET', path + '?request_id=' + id)

    def terminal(path, id, state):
        def check():
            v = current(path, id)
            if v['query']['state'] == state:
                return v
            assert v['query']['state'] == 'pending', v['query']
        return lib.wait_for(check, 13)

    def gap(view):
        # Minimum new-query interval; reads never trigger another sample.
        from datetime import datetime, timezone
        stamp = datetime.fromisoformat(view['query']['requested_at'].replace('Z', '+00:00'))
        time.sleep(max(0, 2.1 - (datetime.now(timezone.utc) - stamp).total_seconds()))

    def signal_owned(proc, sig):
        assert proc.p.poll() is None
        assert Path('/proc/' + str(proc.p.pid) + '/stat').read_text().split()[21] == proc.start
        os.kill(proc.p.pid, sig)

    try:
        run.start_controller()
        raw, _, _ = run.http.raw('GET', '/')
        proof['served_index_sha256'] = hashlib.sha256(raw).hexdigest()
        proof['source_index_sha256_at_check'] = sha(ROOT / 'controller/internal/webui/dist/index.html')
        proof['controller_pid_exe_sha256'] = sha(Path('/proc') / str(run.cp.p.pid) / 'exe')
        assert proof['controller_pid_exe_sha256'] == h['binaries']['controller']['sha256']
        key, path, agent = node(binaries['agent'], 'resource-node')
        proof['agent_pid_exe_sha256'] = sha(Path('/proc') / str(agent.p.pid) / 'exe')
        assert proof['agent_pid_exe_sha256'] == h['binaries']['agent']['sha256']
        assert run.http.api('GET', path)['capability'] == 'supported'
        if a.serve:
            # Private credentials are read only by explicitly authorized local QA.
            lib.write(root / 'private-session.json', dict(origin=run.origin, control_origin=run.node_origin,
                username='admin', password=run.password, node_id=key, resource_path=path, web_ca=str(root / 'controller-keys/web-ca.pem')))
            lib.write(root / 'fixture.json', dict(holder_pid=os.getpid(), controller_pid=run.cp.p.pid,
                holder_start_ticks=Path('/proc/self/stat').read_text().split()[21],
                agent_pid=agent.p.pid, netns=os.readlink('/proc/self/ns/net'), session_file=str(root / 'private-session.json'),
                binaries=h['binaries'], proof=proof, controller_config=str(run.ccfg),
                agent_config=str(root / 'resource-node/agent.json'),
                processes={'controller': {'pid': run.cp.p.pid, 'start_ticks': run.cp.start},
                           'agent': {'pid': agent.p.pid, 'start_ticks': agent.start}}))
            print(json.dumps(dict(status='serving_private_fixture', fixture=str(root / 'fixture.json'))), flush=True)
            def stop(*_):
                raise KeyboardInterrupt()
            signal.signal(signal.SIGTERM, stop)
            while True:
                time.sleep(1)

        # Real authentication and Origin/CSRF wrappers, not a test-only guard.
        anon = lib.HTTP(run.origin, root / 'controller-keys/web-ca.pem')
        anon.raw('GET', path, status=(401,))
        denied = dict(request_id=lib.ident('resq'), window_ms=1000)
        run.http.raw('POST', path + '/query', denied, status=(403,), extra={'X-CSRF-Token': 'wrong'})
        run.http.raw('POST', path + '/query', denied, status=(403,), extra={'Origin': 'https://untrusted.invalid'})
        run.http.raw('POST', path + '/query', {**denied, 'path': '/etc/shadow'}, status=(400,))
        checks.append('real admin session/Origin/CSRF and strict path-free request schema')

        first, _ = query(path)
        good = terminal(path, first, 'completed')
        snap = good['snapshot']
        assert snap['contract'] == 'meshstrata.resources.v1' and snap['interval']['elapsed_ms'] >= 1000
        assert isinstance(snap['memory']['total_bytes'], str) and isinstance(snap['disk']['total_bytes'], str)
        assert 'path' not in snap['disk'] and all('rx_bytes' not in v for v in snap['network']['interfaces'])
        proof['snapshot'] = snap
        repeat, v = query(path, id=first)
        assert v == good and repeat == first
        query(path, window=500, id=first, expected=409)
        query(path, expected=429)
        checks.append('real current authenticated Agent reports once; decimal bytes and reduced public snapshot; idempotence/conflict/rate limit')
        second_key = lib.ident('node')
        run.http.raw('GET', '/api/v1/nodes/' + second_key + '/resources', status=(404,))

        gap(good)
        second, pending = query(path, 5000)
        query(path, expected=409)
        run.http.raw('DELETE', path + '/queries/' + first, status=(409,))
        cancel_view = run.http.api('DELETE', path + '/queries/' + second, status=(200,))
        assert cancel_view['query']['state'] == 'cancelled' and cancel_view['snapshot'] is None
        assert run.http.api('DELETE', path + '/queries/' + second, status=(200,))['query']['state'] == 'cancelled'
        time.sleep(.1)
        assert current(path, second)['query']['state'] == 'cancelled'
        run.http.raw('GET', path + '?request_id=' + first, status=(409,))
        before = lib.ident('resq')
        run.http.raw('DELETE', path + '/queries/' + before, status=(409,))
        query(path, id=before, expected=409)
        checks.append('busy, precise/idempotent cancel, stale read/cancel and cancel-before-start; cancelled report never published')

        gap(pending)
        timed, pending = query(path, 5000)
        signal_owned(agent, signal.SIGSTOP)
        stopped.append(agent)
        expired = terminal(path, timed, 'timed_out')
        assert expired['snapshot'] is None and expired['query']['error_code'] == 'RESOURCE_EXPIRED'
        signal_owned(agent, signal.SIGCONT)
        stopped.remove(agent)
        time.sleep(.2)
        assert current(path, timed)['query']['state'] == 'timed_out'
        recovered, _ = query(path)
        terminal(path, recovered, 'completed')
        checks.append('own Agent SIGSTOP forces actual10s timeout; resume cannot publish expired result and fresh query succeeds')

        previous = current(path, recovered)
        gap(previous)
        dropped, _ = query(path, 5000)
        agent.stop()
        terminal(path, dropped, 'disconnected')
        old_key, old_path, _ = node(old_agent, 'legacy-node')
        assert run.http.api('GET', old_path)['capability'] == 'unsupported'
        _, err = query(old_path, expected=501)
        assert err['error']['code'] == 'RESOURCE_UNSUPPORTED'
        assert run.http.api('GET', old_path)['connection'] == 'online'
        run.http.raw('GET', old_path + '?request_id=' + dropped, status=(409,))
        checks.append('disconnect releases in-flight query; real frozen old Agent remains connected and unsupported without query_status fallback/cross-node leak')
        proof['legacy_agent_sha256'] = sha(old_agent)
        result = dict(status='passed', seconds=round(time.monotonic() - started, 3), checks=checks, proof=proof,
            boundary='own net namespace and newly generated identities; no system services, business readiness, subscription usage or release packaging claim')
        lib.write(root / 'result.json', result)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except KeyboardInterrupt:
        if not a.serve:
            raise
    finally:
        for proc in stopped:
            with contextlib.suppress(ProcessLookupError):
                os.kill(proc.p.pid, signal.SIGCONT)
        for proc in reversed(run.processes):
            proc.stop()


if __name__ == '__main__':
    main()
