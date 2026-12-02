#!/usr/bin/env python3
"""One fresh local setup/renewal flow; no B18, routes or forwarding matrix.

Uses normal signed CLIs/API and own generated identities. Existing coreopenrc
inputs/state are not opened. Raw input, passwords and keys stay in private RAM.
"""
import argparse
import contextlib
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location('renew_q1a', ROOT / 'scripts/integration/i04q1a/local.py')
q = importlib.util.module_from_spec(spec)
spec.loader.exec_module(q)
lib = q.lib


def sha(path):
    with Path(path).open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--private-root', required=True, type=Path)
    p.add_argument('--evidence', required=True, type=Path)
    p.add_argument('--controller', required=True, type=Path)
    p.add_argument('--agent', required=True, type=Path)
    p.add_argument('--mihomo', required=True, type=Path)
    a = p.parse_args()
    os.umask(0o077)
    root = a.private_root.resolve()
    assert root.parent == Path('/tmp') and root.name.startswith('meshstrata-setuprenew-') and not root.exists()
    root.mkdir(mode=0o700)
    expected = {'controller': 'ec73363b491a4d4817489138148d147e4a5ca6ffad6de617d9e5168fca56d4d0',
                'agent': '18e89436d9576c73edd49615532cd08f3fc3073028d28e3ee8a2b88606981e87',
                'mihomo': lib.LOCKED_SHA}
    for role, pin in expected.items():
        assert sha(getattr(a, role)) == pin
    r = q.Run(root, a.controller.resolve(), a.agent.resolve(), a.mihomo.resolve())
    r.skip_expiry = True  # This task checks renewal, not the separate60s inventory-expiry scenario.
    echo = lib.TCP(('127.0.0.1', 0), lib.Echo)
    r.echo = '127.0.0.1:' + str(echo.server_address[1])
    threading.Thread(target=echo.serve_forever, daemon=True).start()
    checks = []
    phase = 'new_Controller_and_Node'
    result = 'fail'
    started = time.monotonic()

    def checkpoint(node):
        state = Path(node['cfg']['state_dir'])
        return {name: sha(state / name) for name in ['identity/management-identity.json',
                'setup/material.json', 'setup/outbox.json', 'runtime/checkpoint.key', 'runtime/api.key']}

    def cli(node, plan, label, code=None, config=None, raw=None):
        data = raw or json.dumps({'contract': 'meshstrata.setup.v1', 'plan': plan, 'enrollment_token': ''}).encode()
        v = subprocess.run([str(r.agent), 'setup', '-config', str(config or node['path']), '-input-stdin'],
                           input=data, capture_output=True, timeout=60)
        lib.write(root / (label + '.stderr'), v.stderr)
        lib.write(root / (label + '.stdout'), v.stdout)
        if code is not None:
            assert v.returncode != 0 and code.encode() in v.stderr, label + ': wrong rejection'
            checks.append({'check': label, 'exit': v.returncode, 'code': code})
            return None
        assert v.returncode == 0, label + ': setup rejected; private stderr retained'
        receipt = json.loads(v.stdout)
        assert receipt['state'] == 'accepted' and receipt['plan'] == plan['plan']
        checks.append({'check': label, 'exit': 0, 'accepted': True})
        return receipt

    try:
        r.start_controller()
        r.fixture()
        node = r.node_setup(0, [])
        phase = 'new_plan_with_same_approved_choices'
        url = '/api/v1/nodes/' + node['id']
        current = r.http.api('GET', url)
        plan = r.http.api('POST', url + '/setup-plan', {'expected_revision': current['revision'],
            'idempotency_key': lib.ident('renew'), 'contract': 'meshstrata.setup.v1',
            'choices': node['cfg']['runtime']['setup']['choices']})
        before = checkpoint(node)
        phase = 'live_Agent_lock_rejection'
        cli(node, plan, 'live-agent-lock', 'SETUP_UNAVAILABLE')
        assert checkpoint(node) == before
        node['process'].stop()
        r.cli(r.agent, 'stop-runtime', node['path'])
        phase = 'wrong_input_rejections'
        bad = json.loads(json.dumps(plan))
        bad['plan']['digest'] = '0' * 64
        cli(node, bad, 'wrong-digest', 'SETUP_LOCAL_MISMATCH')
        expired = dict(plan, expires_at='2000-01-01T00:00:00Z')
        cli(node, expired, 'expired-plan', 'SETUP_PLAN_STALE')
        payload = {'contract': 'meshstrata.setup.v1', 'plan': plan, 'enrollment_token': '', 'extra': True}
        cli(node, plan, 'unknown-field', 'SETUP_LOCAL_MISMATCH', raw=json.dumps(payload).encode())
        duplicate = ('{"contract":"meshstrata.setup.v1","contract":"meshstrata.setup.v1","plan":' +
                     json.dumps(plan) + ',"enrollment_token":""}').encode()
        cli(node, plan, 'duplicate-field', 'SETUP_LOCAL_MISMATCH', raw=duplicate)
        denied = json.loads(json.dumps(plan))
        denied['choices']['canary']['port'] = 1 if denied['choices']['canary']['port'] != 1 else 2
        denied['plan']['digest'] = hashlib.sha256(json.dumps(denied['choices'], separators=(',', ':')).encode()).hexdigest()
        cli(node, denied, 'changed-unapproved-choice', 'LOCAL_POLICY_DENIED')
        mismatch = json.loads(json.dumps(node['cfg']))
        mismatch['runtime']['setup']['material']['id'] = lib.ident('material')
        private_config = root / 'wrong-material-config.json'
        lib.write(private_config, mismatch)
        cli(node, plan, 'wrong-material-binding', 'SETUP_LOCAL_MISMATCH', config=private_config)
        link = root / 'state-link'
        link.symlink_to(Path(node['cfg']['state_dir']))
        mismatch = json.loads(json.dumps(node['cfg']))
        mismatch['state_dir'] = str(link)
        lib.write(private_config, mismatch)
        cli(node, plan, 'symlink-state', 'SETUP_UNAVAILABLE', config=private_config)
        assert checkpoint(node) == before, 'a rejected input changed prior identity/outbox/keys'
        phase = 'stopped_Agent_new_plan_normal_setup'
        receipt = cli(node, plan, 'same-identity-new-plan')
        after = checkpoint(node)
        assert all(after[n] == before[n] for n in before if n != 'setup/outbox.json')
        assert after['setup/outbox.json'] != before['setup/outbox.json']
        assert cli(node, plan, 'new-plan-replay') == receipt
        phase = 'normal_apply_and_current_ready'
        reported = r.http.api('GET', url + '/setup')
        assert reported['state'] == 'reported' and reported['plan'] == plan['plan']
        r.http.api('POST', url + '/setup-apply', {'expected_revision': plan['node_revision'],
            'idempotency_key': lib.ident('apply'), 'contract': 'meshstrata.setup.v1',
            'plan': reported['plan'], 'report': reported['report']}, status=(202,))
        node['process'] = r.launch(r.agent, node['path'], 'agent-after-renewal')
        ready = lib.wait_for(lambda: r.ready(node['id']), 45)
        assert ready['prepared']['hop']['dns'] == reported['candidate']['dns']['pin']
        checks.append({'check': 'renewed_plan_apply_current_ready', 'passed': True,
                       'same_identity_and_private_material': True})
        result = 'pass'
        phase = 'complete'
    finally:
        r.close()
        assert all(p.p.poll() is not None for p in r.processes)
        echo.shutdown()
        echo.server_close()
        if hasattr(r, 'reality'):
            r.reality.shutdown()
            r.reality.server_close()
        evidence = {'result': result, 'phase': phase, 'checks': checks,
                    'seconds': round(time.monotonic() - started, 6), 'binary_sha256': expected,
                    'scope': 'own fresh local HTTPS/mTLS setup only; no existing state, B18, routes or forwarding',
                    'private_root': str(root), 'owned_processes_stopped': True}
        a.evidence.parent.mkdir(parents=True, exist_ok=True)
        a.evidence.write_text(json.dumps(evidence, indent=2) + '\n')
        print(json.dumps({'result': result, 'phase': phase, 'checks': len(checks)}))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
