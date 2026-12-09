"""Reuse owned HTTPS fixture, without usage tracing or a managed proxy kernel."""
import importlib.util
from pathlib import Path
import types

ROOT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location('log_policy_https', ROOT / 'scripts/integration/b16usage/fixture.py')
https = importlib.util.module_from_spec(spec)
spec.loader.exec_module(https)
lib = https.lib


def make(inputs, out):
    # The existing HTTPS adapter verifies the actually embedded index or serves
    # the exact handed-off static bytes over the same trusted origin and real API.
    inputs = dict(inputs, mihomo='/unused')
    run = https.make(inputs, out, https.TraceReads())

    def launch(self, binary, config, label):
        process = lib.Owned([binary, 'run', '-config', config], self.root / (label + '.log'),
                            start_new_session=True)
        self.processes.append(process)
        return process

    run.launch = types.MethodType(launch, run)
    return run


def enroll(run, out):
    created = run.http.api('POST', '/api/v1/nodes', dict(
        expected_revision=0, idempotency_key=lib.ident('logs'), name='Log policy real Agent',
        connection_mode='direct', role='node', control_address='127.0.0.1', proxy_address='127.0.0.1'))
    folder = out / 'owned-agent'
    folder.mkdir(mode=0o700)
    lib.write(folder / 'ca.pem', created['ca_pem'])
    lib.write(folder / 'token', created['token'])
    config = folder / 'agent.json'
    lib.write(config, dict(state_dir=str(folder / 'state'), log_level='warn', control=dict(
        mode='control_only', controller_url=run.node_origin, ca_file=str(folder / 'ca.pem'),
        ca_fingerprint=created['ca_fingerprint'], node_id=created['node_id'], token_file=str(folder / 'token'))))
    run.cli(run.agent, 'enroll', config)
    process = run.launch(run.agent, config, 'owned-agent')
    node = '/api/v1/nodes/' + created['node_id']
    lib.wait_for(lambda: run.http.api('GET', node + '/resources')['connection'] == 'online', 30)
    run.passwords.append(created['token'])
    return dict(id=created['node_id'], config=config, state=folder / 'state', process=process)
