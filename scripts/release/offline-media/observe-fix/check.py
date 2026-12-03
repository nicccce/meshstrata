#!/usr/bin/env python3
"""Own network namespace only: served bytes, exact profile, cold empty restore.

No host services, node deployment, forwarding or browser acceptance claims.
Secrets stay in the new private run, never in the distributable medium.
"""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from urllib.parse import quote

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[4]
spec = importlib.util.spec_from_file_location('ordinary', ROOT / 'scripts/integration/i03c/local.py')
lib = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lib)
BASE = ROOT / '.local/b16rc-delivery/meshstrata-b16-local-rc1'


def sha(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for b in iter(lambda: f.read(128 << 10), b''):
            h.update(b)
    return h.hexdigest()


def invoke(argv, ok=True, expect=None):
    r = subprocess.run([str(v) for v in argv], stdin=subprocess.DEVNULL, capture_output=True, timeout=180)
    assert (r.returncode == 0) == ok, (r.returncode, r.stderr.decode()[:300])
    assert expect is None or expect.encode() in r.stderr, r.stderr.decode()[:300]
    return json.loads(r.stdout) if ok else r.returncode


def prefix(service, controller):
    addon = Path(service['directory'])
    delta = Path(controller['directory'])
    return ['sh', addon / 'controller-service.sh', '--trust-key', addon / 'review-key.pub',
            '--trust-key-sha256', service['public_key_sha256'], '--service-tool-sha256', service['service_tool_sha256']], [
            '--product-dir', BASE / 'roles/node', '--product-trust-key', BASE / 'review-key.pub',
            '--product-trust-key-sha256', '9f76c35df648cd579e126ca5ec32bb39aeeb18c14d0c856258588b5c0e2e2678',
            '--controller-delta-dir', delta, '--controller-delta-trust-key', delta / 'review-key.pub',
            '--controller-delta-trust-key-sha256', controller['public_key_sha256'],
            '--recovery-dir', BASE / 'roles/recovery', '--recovery-trust-key', BASE / 'review-key.pub',
            '--recovery-trust-key-sha256', '9f76c35df648cd579e126ca5ec32bb39aeeb18c14d0c856258588b5c0e2e2678']


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run', required=True, type=Path)
    a = p.parse_args()
    assert os.readlink('/proc/self/ns/net') != os.readlink('/proc/1/ns/net'), 'requires own unshare --net namespace'
    os.umask(0o077)
    root = a.run.resolve()
    assert not root.exists() and root.is_relative_to(ROOT / '.local')
    root.mkdir(parents=True, mode=0o700)
    h = json.loads((ROOT / '.local/offline-media-observe-fix-handoff.json').read_text())
    controller = Path(h['controller']['directory']) / 'meshstrata-controller'
    assert sha(controller) == h['controller']['controller_sha256']
    ui = json.loads((controller.parent / 'frontend-manifest.json').read_text())
    pre, trust = prefix(h['service'], h['controller'])
    checks = []
    started = time.monotonic()
    run = lib.Run(root, controller, BASE / 'roles/node/meshstrata-agent', BASE / 'roles/node/mihomo')
    run.echo = '127.0.0.1:' + str(lib.port())
    proof = {}
    try:
        result = invoke(pre + ['verify'] + trust)
        assert result['profile'] == h['profile'] and result['controller_sha256'] == sha(controller)
        checks.append('new fixed Controller/Node/Recovery signature and role verification')
        for platform in ['systemd', 'openrc']:
            invoke(pre + ['check-input'] + trust + ['--platform', platform, '--public-origin', 'https://127.0.0.1:18443',
                '--listen', '127.0.0.1:18443', '--control-origin', 'https://127.0.0.1:18444', '--control-listen',
                '127.0.0.1:18444', '--canary', run.echo, '--tls-mode', 'local', '--approve-local-policy'])
        checks.append('systemd/OpenRC public policy check-input; no install')
        run.start_controller()
        def served(label, proc):
            assert sha(Path('/proc') / str(proc.p.pid) / 'exe') == sha(controller)
            count = 0
            for n, expected in ui.items():
                if any(part.startswith('.') for part in Path(n).parts):
                    continue
                raw, _, _ = run.http.raw('GET', '/' + quote(n))
                assert hashlib.sha256(raw).hexdigest() == expected, n
                count += 1
            uid = int(next(line for line in (Path('/proc') / str(proc.p.pid) / 'status').read_text().splitlines() if line.startswith('Uid:')).split()[1])
            assert uid == os.geteuid()
            proof[label] = dict(pid_exe_sha256=sha(controller), uid=uid, files=count,
                                frontend_index_sha256=ui['index.html'], frontend_manifest_sha256=sha(controller.parent / 'frontend-manifest.json'))
        served('live', run.cp)
        created = run.http.api('POST', '/api/v1/nodes', dict(expected_revision=0, idempotency_key=lib.ident('issue'),
            name='Observe fix cold catalog', connection_mode='direct', role='node', control_address='127.0.0.1', proxy_address='127.0.0.1'))
        node = created['node_id']
        checks.append('actual new PID/exe and every served nonhidden UI asset match reviewed compiled bytes; admin HTTPS login')
        run.cp.stop()
        keys, archives = root / 'separate-keys', root / 'private-backups'
        keys.mkdir(mode=0o700)
        archives.mkdir(mode=0o700)
        key, archive = keys / 'profile.key', archives / 'new.msb'
        invoke(pre + ['recovery-keygen'] + trust + ['--output', key])
        native = BASE / 'roles/recovery/meshstrata-recovery'
        release = ['-release-dir', BASE / 'roles/node', '-trust-key', BASE / 'review-key.pub',
                   '-trust-key-sha256', '9f76c35df648cd579e126ca5ec32bb39aeeb18c14d0c856258588b5c0e2e2678']
        backup = invoke([native, 'backup', *release, '-controller-binary', controller, '-controller-sha256', sha(controller),
                         '-config', run.ccfg, '-key-file', key, '-output', archive, '-ack-services-stopped'])
        proof['backup'] = backup
        old = json.loads((ROOT / '.local/core-egress-deploy-handoff.json').read_text())
        old_pre, old_trust = prefix(dict(directory=old['directory'], public_key_sha256=old['public_key_sha256'],
            service_tool_sha256=old['service_tool_sha256']), dict(directory=old['roles']['controller']['directory'],
            public_key_sha256=old['roles']['controller']['key_sha256']))
        denied = root / 'old-profile-denied'
        invoke(old_pre + ['restore'] + old_trust + ['--input', archive, '--key-file', key, '--target', denied,
            '--ack-snapshot-boundary'], ok=False, expect='BACKUP_VERSION_OR_RELEASE_MISMATCH')
        assert not denied.exists()
        checks.append('new cold backup rejected by authentic old Controller profile before target creation')
        wrong = list(trust)
        wrong[wrong.index('--controller-delta-dir') + 1] = Path(old['roles']['controller']['directory'])
        invoke(pre + ['verify'] + wrong, ok=False, expect='B17_PACKAGE_UNTRUSTED')
        checks.append('new service profile refuses original signed Controller delta')
        target = root / 'recovered'
        proof['restore'] = invoke(pre + ['restore'] + trust + ['--input', archive, '--key-file', key,
            '--target', target, '--ack-snapshot-boundary'])
        restored = run.launch(controller, target / 'controller/config.json', 'restored-controller')
        run.http = lib.HTTP(run.origin, root / 'controller-keys/web-ca.pem')
        lib.wait_for(lambda: run.http.api('GET', '/readyz'))
        run.login()
        dto = run.http.api('GET', '/api/v1/nodes/' + node)
        assert dto.get('id', dto.get('node_id')) == node
        served('restored', restored)
        checks.append('exact new-profile empty-target restore; original UID ordinary CLI admin login/catalog/UI')
        proof['version'] = json.loads(subprocess.check_output([str(controller), 'version']))
        proof['schema_changed'] = False
        result = dict(status='passed', profile=h['profile'], checks=checks, proof=proof,
                      seconds=round(time.monotonic() - started, 3), boundary='private net namespace; no init install, browser, ready-node or forwarding claim')
        lib.write(root / 'result.json', result)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    finally:
        for proc in reversed(run.processes):
            proc.stop()


if __name__ == '__main__':
    main()
