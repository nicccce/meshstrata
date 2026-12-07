#!/usr/bin/env python3
"""Exercise the embedded Node Logs page against an enrolled Agent on private loopback."""
import argparse
import datetime
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location('journey', ROOT / 'scripts/integration/i04journey/local.py')
journey = importlib.util.module_from_spec(spec)
spec.loader.exec_module(journey)
lib = journey.lib


def digest(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--backend-ready', type=Path, required=True, help='JSON with binaries.{controller,agent}.{path,sha256}')
    parser.add_argument('--ui-manifest', type=Path, required=True, help='expected compiled frontend asset digests')
    args = parser.parse_args()
    net = os.readlink('/proc/self/ns/net')
    if 'B16LOGS_OUTER_NET' not in os.environ:
        os.execvpe('unshare', ['unshare', '--mount-proc', '--pid', '--net', '--fork', '--kill-child=KILL',
                             sys.executable, '-B', __file__, *sys.argv[1:]], dict(os.environ, B16LOGS_OUTER_NET=net))
    assert os.getpid() == 1 and os.environ['B16LOGS_OUTER_NET'] != net, 'private process and network namespaces required'
    os.umask(0o077)
    bins = json.loads(args.backend_ready.read_text())['binaries']
    for role in ('agent', 'controller'):
        assert digest(bins[role]['path']) == bins[role]['sha256'], role
    assets = json.loads(args.ui_manifest.read_text())
    assert 'index.html' in assets
    subprocess.run(['ip', 'link', 'set', 'lo', 'up'], check=True)
    out = Path(tempfile.mkdtemp(dir='/tmp', prefix='meshstrata-b16logs-'))
    print(out, flush=True)
    fixture = journey.Journey(out, Path(bins['controller']['path']), Path(bins['agent']['path']), Path('/unused'))
    fixture.echo = '127.0.0.1:19001'
    try:
        fixture.start_controller()
        assert digest(Path('/proc', str(fixture.cp.p.pid), 'exe')) == bins['controller']['sha256']
        html = fixture.http.raw('GET', '/')[0]
        assert hashlib.sha256(html).hexdigest() == assets['index.html'], 'embedded UI differs from handoff'
        node = fixture.http.api('POST', '/api/v1/nodes', dict(
            expected_revision=0, idempotency_key=lib.ident('logs'), name='Log acceptance Agent',
            connection_mode='direct', role='node', control_address='127.0.0.1', proxy_address='127.0.0.1'))
        state = out / 'agent-state'
        lib.write(out / 'agent-ca.pem', node['ca_pem'])
        lib.write(out / 'agent-token', node['token'])
        config = out / 'agent.json'
        lib.write(config, dict(state_dir=str(state), log_level='info', control=dict(
            mode='control_only', controller_url=fixture.node_origin, ca_file=str(out / 'agent-ca.pem'),
            ca_fingerprint=node['ca_fingerprint'], node_id=node['node_id'], token_file=str(out / 'agent-token'))))
        fixture.cli(fixture.agent, 'enroll', config)
        agent = fixture.launch(fixture.agent, config, 'ordinary-agent')
        assert digest(Path('/proc', str(agent.p.pid), 'exe')) == bins['agent']['sha256']
        node_path = '/api/v1/nodes/' + node['node_id']
        lib.wait_for(lambda: fixture.http.api('GET', node_path + '/resources')['connection'] == 'online')
        browser_input = out / 'input.json'
        lib.write(browser_input, dict(root=str(ROOT), origin=fixture.origin, password=fixture.password,
            node_id=node['node_id'], assets=assets, output=str(out), web_cert=str(out / 'browser-tls/web-cert.pem')))
        env = dict(os.environ, LD_LIBRARY_PATH=str(ROOT / '.local/browser-check/libs/usr/lib/x86_64-linux-gnu'),
                   FONTCONFIG_FILE=str(ROOT / '.local/browser-check/fonts.conf'))
        subprocess.run(['node', str(Path(__file__).with_name('journey.mjs')), str(browser_input)],
                       env=env, check=True, timeout=60)
        records = json.loads((out / 'response.json').read_text())['records']
        disk_records = [json.loads(line) for path in (state / 'logs').glob('agent.*.log')
                        for line in path.read_text().splitlines()]
        def identity(record):
            return datetime.datetime.fromisoformat(record['time']), record['level'], record['msg']
        disk_entries = {identity(row) for row in disk_records}
        assert records and all(identity(row) in disk_entries for row in records), 'different Agent log contents'
        assert any(row['msg'] == 'Agent started' for row in records), 'startup entry absent'
        fixture.http.raw('POST', node_path + '/logs/tail', {'max_lines': 201, 'max_bytes': 4096}, status=(400,))
        agent.stop()
        lib.wait_for(lambda: fixture.http.api('GET', node_path + '/resources')['connection'] == 'offline')
        offline = fixture.http.api('POST', node_path + '/logs/tail', {'max_lines': 50, 'max_bytes': 4096},
                                   status=(409,))
        assert offline['error']['code'] == 'LOG_OFFLINE'
        summary = json.loads((out / 'browser-result.json').read_text())
        summary.update(status='pass', backend_sha256={r:bins[r]['sha256'] for r in ('controller','agent')},
                       index_sha256=assets['index.html'], disk_matches=len(records),
                       line_limit_rejection=400, disconnected='LOG_OFFLINE')
        print(json.dumps(summary))
        lib.write(out / 'result.json', summary)
    finally:
        for proc in reversed(fixture.processes):
            proc.stop()


if __name__ == '__main__':
    main()
