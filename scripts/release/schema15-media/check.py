#!/usr/bin/env python3
"""Producer checks for frozen first-install media; never install host services."""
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
ROOT = Path(__file__).resolve().parents[3]


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def invoke(args, env, ok=True):
    result = subprocess.run(list(map(str, args)), capture_output=True, stdin=subprocess.DEVNULL, env=env, timeout=120)
    assert (result.returncode == 0) == ok, 'unexpected public CLI exit ' + str(result.returncode)
    if not ok:
        return result.returncode
    return json.loads(result.stdout) if result.stdout.lstrip().startswith(b'{') else result.stdout.decode().strip()


def static(media, out, env):
    proof, checks = {}, []
    entry = ['sh', media / 'media.sh']
    assert invoke(entry + ['verify'], env).startswith('SCHEMA15_MEDIA_VERIFIED')
    checks.append('transport plus native exact signed Node/Recovery/service verification')
    pin = sha(media / 'review-key.pub')
    result = subprocess.run(['openssl', 'pkeyutl', '-verify', '-rawin', '-pubin', '-inkey', str(media / 'review-key.pub'), '-in', str(media / 'SHA256SUMS'), '-sigfile', str(media / 'SHA256SUMS.sig')], capture_output=True, timeout=10)
    assert result.returncode == 0
    checks.append('fresh local top-level development signature; no independent or production authorization claimed')
    policy = ['--role', 'both', '--public-origin', 'https://127.0.0.1:18443', '--listen', '127.0.0.1:18443', '--control-origin', 'https://127.0.0.1:18444', '--control-listen', '127.0.0.1:18444', '--canary', '127.0.0.1:19001', '--tls-mode', 'local', '--approve-local-policy']
    for platform in ['systemd', 'openrc']:
        invoke(entry + ['svc', 'check-input', '--platform', platform, *policy], env)
    low = list(policy)
    low[low.index('--listen') + 1] = '127.0.0.1:443'
    invoke(entry + ['svc', 'check-input', '--platform', 'openrc', *low], env, ok=False)
    invoke(entry + ['svc', 'check-input', '--platform', 'systemd', *low], env)
    checks.append('both-role public check-input for systemd/OpenRC; OpenRC low listen rejected and Ubuntu existing valid low listen accepted; no installation')
    for args in [['svc', 'verify', '--product-dir', '/wrong'], ['node', '--bundle', '/wrong'], ['recovery', 'restore', '-controller-sha256', '0' * 64]]:
        invoke(entry + args, env, ok=False)
    checks.append('public entry refuses caller overrides of fixed role/trust/recovery pins')
    version = invoke(entry + ['recovery', 'version'], env)
    assert version['component'] == 'recovery'
    proof['recovery_version'] = version
    for role, path in [('controller', media / 'roles/node/meshstrata-controller'), ('agent', media / 'roles/node/meshstrata-agent'), ('installer', media / 'roles/node/meshstrata-installer'), ('service', media / 'roles/service/meshstrata-service'), ('recovery', media / 'roles/recovery/meshstrata-recovery')]:
        assert b'INTERP' not in subprocess.check_output(['readelf', '-l', str(path)])
    checks.append('all executable roles are static Linux amd64 ELF without an interpreter')
    source = json.loads((media / 'ui/frontend-source.json').read_text())
    assets = json.loads((media / 'ui/frontend-manifest.json').read_text())
    assert source['commit'] == 'cd9af68d0d9087be816e99ea14943fe890dc7fbb' and source['compiled'] == assets
    assert assets == {str(p.relative_to(media / 'ui/frontend')): sha(p) for p in (media / 'ui/frontend').rglob('*') if p.is_file()}
    for line in subprocess.check_output(['git', 'ls-tree', '-r', source['commit'], '--', 'controller/web'], cwd=ROOT).decode().splitlines():
        meta, name = line.split('\t')
        raw = (ROOT / name).read_bytes()
        assert hashlib.sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest() == meta.split()[2]
        assert hashlib.sha256(raw).hexdigest() == source['files'][name]
    checks.append('every frontend source matches cd9af68 and every compiled asset matches its frozen manifest')
    proof.update(public_key_file_sha256=pin, frontend_index_sha256=assets['index.html'], frontend_files=len(assets))
    return dict(status='passed', checks=checks, proof=proof, boundary='Producer file/native/check-input checks only; no native init service installation or independent trust acceptance.')


def runtime(media, out, env):
    assert os.readlink('/proc/self/ns/net') != os.readlink('/proc/1/ns/net'), 'own network namespace required'
    spec = importlib.util.spec_from_file_location('media_ordinary', ROOT / 'scripts/integration/i03c/local.py')
    lib = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(lib)
    node = media / 'roles/node'
    controller = node / 'meshstrata-controller'
    run = lib.Run(out, controller, node / 'meshstrata-agent', node / 'mihomo')
    run.echo = '127.0.0.1:19001'
    entry = ['sh', media / 'media.sh']
    proof, checks = {}, []
    try:
        run.start_controller()
        assets = json.loads((media / 'ui/frontend-manifest.json').read_text())
        assert sha('/proc/%d/exe' % run.cp.p.pid) == sha(controller)
        for name, digest in assets.items():
            raw, _, _ = run.http.raw('GET', '/' + quote(name))
            assert hashlib.sha256(raw).hexdigest() == digest
        proof['served_assets'] = len(assets)
        proof['actual_controller_sha256'] = sha('/proc/%d/exe' % run.cp.p.pid)
        checks.append('new actual Controller HTTPS/admin CLI serves every cd9af68 frozen UI asset')
        created = run.http.api('POST', '/api/v1/nodes', dict(expected_revision=0, idempotency_key=lib.ident('media'), name='New media recovery catalog', connection_mode='direct', role='node', control_address='127.0.0.1', proxy_address='127.0.0.1'))
        run.passwords.append(created['token'])
        current = run.http.api('GET', '/api/v1/settings/logs')
        assert current['configured'] is False
        base = dict(level='info', file_bytes=2048, files=3, total_bytes=6144, retention_seconds=120)
        saved = run.http.api('PUT', '/api/v1/settings/logs', dict(expected_revision=current['revision'], idempotency_key=lib.ident('base'), policy=base))
        assert saved['controller']['state'] == 'confirmed'
        debug_body = dict(expected_revision=saved['revision'], idempotency_key=lib.ident('debug'), duration_seconds=2)
        debug = run.http.api('POST', '/api/v1/settings/logs/debug', debug_body)
        lib.wait_for(lambda: run.http.api('GET', '/api/v1/settings/logs')['controller']['report']['debug_state'] == 'expired', 6)
        run.cp.stop()
        state = Path(json.loads(run.ccfg.read_text())['state_dir'])
        original_policy = (state / 'logs/.managed-policy.json').read_bytes()
        assert json.loads(original_policy)['consumed'] is True
        keys, backups = out / 'separate-keys', out / 'private-backups'
        keys.mkdir(mode=0o700)
        backups.mkdir(mode=0o700)
        key, archive, target = keys / 'recovery.key', backups / 'new.msb', out / 'recovered'
        invoke(entry + ['recovery', 'keygen', '-output', key], env)
        proof['backup'] = invoke(entry + ['recovery', 'backup', '-config', run.ccfg, '-key-file', key, '-output', archive, '-ack-services-stopped'], env)
        proof['restore'] = invoke(entry + ['recovery', 'restore', '-input', archive, '-key-file', key, '-target', target, '-ack-snapshot-boundary'], env)
        assert (target / 'controller/state/logs/.managed-policy.json').read_bytes() == original_policy
        assert not list((target / 'controller/state/logs').glob('*.log'))
        checks.append('this exact new media recovery entry cold-backs up/empty-restores the new Controller, preserving consumed policy bytes and excluding stream files')
        old_target = out / 'old-profile-denied'
        old = ROOT / '.local/b16rc-delivery/meshstrata-b16-local-rc1/roles'
        invoke([old / 'recovery/meshstrata-recovery', 'restore', '-release-dir', old / 'node', '-trust-key', old / 'node/review-key.pub', '-trust-key-sha256', '9f76c35df648cd579e126ca5ec32bb39aeeb18c14d0c856258588b5c0e2e2678', '-input', archive, '-key-file', key, '-target', old_target, '-ack-snapshot-boundary'], env, ok=False)
        assert not old_target.exists()
        checks.append('original signed schema12 profile rejects this new archive before target creation')
        restored = run.launch(controller, target / 'controller/config.json', 'restored-controller')
        lib.wait_for(lambda: run.http.api('GET', '/readyz'))
        run.http.raw('GET', '/api/v1/auth/session', status=(401,))
        run.login()
        assert run.http.api('GET', '/api/v1/nodes/' + created['node_id'])['id'] == created['node_id']
        replay = run.http.api('POST', '/api/v1/settings/logs/debug', debug_body)
        assert replay['replayed'] and replay['debug_until'] == debug['debug_until']
        assert replay['controller']['report']['effective_level'] == 'info'
        for name, digest in assets.items():
            raw, _, _ = run.http.raw('GET', '/' + quote(name))
            assert hashlib.sha256(raw).hexdigest() == digest
        assert sha('/proc/%d/exe' % restored.p.pid) == sha(controller)
        checks.append('new-profile restored ordinary Controller CLI: old session invalid, login/catalog intact, exact debug replay never renews, all new UI assets unchanged')
        proof['restored_controller_sha256'] = sha('/proc/%d/exe' % restored.p.pid)
        proof['policy_sha256'] = hashlib.sha256(original_policy).hexdigest()
        return dict(status='passed', checks=checks, proof=proof, boundary='Producer new-Controller-only matching recovery smoke in own net namespace; no Agent V2 recovery or systemd/OpenRC installation acceptance claimed.')
    finally:
        run.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--media', type=Path, required=True)
    parser.add_argument('--run', type=Path, required=True)
    parser.add_argument('--runtime', action='store_true')
    args = parser.parse_args()
    assert not args.run.exists(), 'own new result directory required'
    os.umask(0o077)
    args.run.mkdir(mode=0o700)
    env = dict(os.environ, TMPDIR=str(args.run))
    began = time.monotonic()
    try:
        result = (runtime if args.runtime else static)(args.media.resolve(), args.run.resolve(), env)
    except BaseException as error:
        result = dict(status='failed', error_type=type(error).__name__, boundary='Private failure retained; no acceptance claimed')
        (args.run / 'result.json').write_text(json.dumps(result, indent=2) + '\n')
        raise
    result['seconds'] = round(time.monotonic() - began, 3)
    (args.run / 'result.json').write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
