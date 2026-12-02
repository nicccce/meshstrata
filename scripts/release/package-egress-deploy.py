#!/usr/bin/env python3
"""Small fixed-profile adapter; reuse signed roles and build only B17 service glue."""
import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile
import threading

ROOT = Path(__file__).resolve().parents[2]
B16 = ROOT / '.local/b16rc-delivery/meshstrata-b16-local-rc1'
B17 = ROOT / '.local/b17-release/controller-service-v1'
SOURCE = ROOT / '.local/b17/source'
DELTA = ROOT / '.local/core-egress-release/controller-egress-recovery-v1'
CHANGES = ['installer/controller-service/' + n for n in ['main.go', 'trust.go', 'profile.go', 'profile_test.go']]
DOC = 'documents/deployment/CORE-EGRESS-DEPLOY.md'
SCRIPT = 'scripts/release/package-egress-deploy.py'


def sha(p):
    with Path(p).open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def dump(p, obj):
    p.write_text(json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2) + '\n')


def run(args, **kw):
    return subprocess.check_output([str(a) for a in args], **kw)


def check_signed(path, pin, sums):
    assert sha(path / 'review-key.pub') == pin
    assert sha(path / 'SHA256SUMS') == sums
    run(['openssl', 'pkeyutl', '-verify', '-rawin', '-pubin', '-inkey', path / 'review-key.pub', '-in', path / 'SHA256SUMS', '-sigfile', path / 'SHA256SUMS.sig'])
    subprocess.run(['sha256sum', '-c', '--quiet', 'SHA256SUMS'], cwd=path, check=True)


def clone_cache_index(dest):
    # Index entries can be rewritten by Go: copy those tiny files. Immutable,
    # content-addressed data are read through links; all new cache data are tmpfs.
    src = ROOT / '.local/cache/go'
    for parent, dirs, names in os.walk(src):
        folder = dest / Path(parent).relative_to(src)
        folder.mkdir(parents=True, exist_ok=True)
        for name in names:
            old = Path(parent) / name
            if name.endswith('-a'):
                shutil.copyfile(old, folder / name)
            elif name.endswith('-d') or old.parent.name.endswith('-d'):
                (folder / name).symlink_to(old)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output', required=True, type=Path)
    p.add_argument('--signing-key', required=True, type=Path)
    a = p.parse_args()
    out = a.output.resolve()
    assert out.is_relative_to(Path('/tmp')) and not out.exists(), 'new own tmpfs path only'
    archive = out.with_suffix('.tar.gz')
    assert not archive.exists()
    key = a.signing_key.resolve()
    assert key.stat().st_mode & 0o077 == 0 and key.parent.stat().st_mode & 0o077 == 0
    assert shutil.disk_usage('/tmp').free >= 200 * 1024**2, 'need 200 MiB temporary headroom; never delete old evidence'
    # Verify outer B16 signature and its complete index, then separate role signatures.
    assert sha(B16 / 'review-key.pub') == '9f76c35df648cd579e126ca5ec32bb39aeeb18c14d0c856258588b5c0e2e2678'
    run(['openssl', 'pkeyutl', '-verify', '-rawin', '-pubin', '-inkey', B16 / 'review-key.pub', '-in', B16 / 'SHA256SUMS', '-sigfile', B16 / 'SHA256SUMS.sig'])
    subprocess.run(['sha256sum', '-c', '--quiet', 'SHA256SUMS'], cwd=B16, check=True)
    check_signed(B16 / 'roles/node', sha(B16 / 'review-key.pub'), '7babec439ec1add1fcf2f41645e91f41bfbdb9bb5ce6ea97cfd96d8b10a94e29')
    check_signed(B16 / 'roles/recovery', sha(B16 / 'review-key.pub'), 'd166c2f72880353fc962b1f3af63b11ceae0783d99631d1c3725e34054169487')
    check_signed(B17, '2e496228d5a143837372f4685004062601a0a9e82d75f7f582f4b80f14f5c1e8', 'd4cc74475560582a3a65183096f1216593bb4c16f106d1b03b2492093f6caa3d')
    check_signed(DELTA, 'd3c3ca788f1da85dfbf1c15eca6f136527c78a2ae948f076310464acfb1f0781', 'a53228cfea91e3b00c4e4f2d57dff5716f6b55f80558567bb3b1d6111d1be6ce')
    assert sha(DELTA.with_suffix('.tar.gz')) == '79fdd6db07eac7d7c8283cea786605239dea3f5b84b028394addd4a480e352ee'
    old_inventory = json.loads((B17 / 'source-files.json').read_text())
    assert all(sha(SOURCE / n) == h for n, h in old_inventory.items())
    out.mkdir(mode=0o755, parents=True)
    inventory = dict(old_inventory)
    for name in CHANGES + [DOC, SCRIPT]:
        dest = out / 'source/delta' / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, dest)
        inventory[name] = sha(dest)
    dump(out / 'source-files.json', inventory)
    overlays = {'Replace': {str(SOURCE / n): str(out / 'source/delta' / n) for n in CHANGES}}
    dump(out / 'source/build-overlay.json', overlays)
    space = {'root_before': shutil.disk_usage(ROOT).free, 'tmp_before': shutil.disk_usage('/tmp').free}
    stop = threading.Event()
    def observe():
        while not stop.wait(0.2):
            space['minimum_root_free'] = min(space.get('minimum_root_free', space['root_before']), shutil.disk_usage(ROOT).free)
            space['minimum_tmp_free'] = min(space.get('minimum_tmp_free', space['tmp_before']), shutil.disk_usage('/tmp').free)
    observer = threading.Thread(target=observe)
    observer.start()
    try:
        with tempfile.TemporaryDirectory(prefix='meshstrata-egress-adapter-build-') as scratch:
            scratch = Path(scratch)
            cache = scratch / 'cache'
            clone_cache_index(cache)
            (scratch / 'tmp').mkdir()
            env = dict(os.environ, CGO_ENABLED='0', GOMAXPROCS='1', GOOS='linux', GOARCH='amd64', GOTOOLCHAIN='local',
                       GOPROXY='off', GOSUMDB='off', GOCACHE=str(cache), GOTMPDIR=str(scratch / 'tmp'))
            common = ['flock', '-w', '40', ROOT / '.local/cache/backend-check.lock', 'go', '-C', SOURCE]
            flags = ['-overlay=' + str(out / 'source/build-overlay.json'), '-mod=readonly', '-p', '1']
            for action in ['test', 'vet']:
                with (out / ('source/' + action + '.log')).open('wb') as log:
                    subprocess.run(list(map(str, common + [action] + flags + ['./installer/controller-service'])), env=env, check=True, stdout=log, stderr=subprocess.STDOUT)
            subprocess.run(list(map(str, common + ['build'] + flags + ['-trimpath', '-buildvcs=false', '-ldflags=-buildid=', '-o', out / 'meshstrata-service', './installer/controller-service'])), env=env, check=True)
    finally:
        stop.set()
        observer.join()
    with tarfile.open(out / 'source.tar.gz', 'x:gz') as t:
        for n in CHANGES + [DOC, SCRIPT]:
            t.add(out / 'source/delta' / n, arcname=n)
        for n in ['test.log', 'vet.log', 'build-overlay.json']:
            t.add(out / 'source' / n, arcname='checks/' + n)
    shutil.rmtree(out / 'source')  # Only this invocation's transient build inputs.
    assert all(sha(SOURCE / n) == h for n, h in old_inventory.items())
    for name in ['controller-service.sh', 'meshstrata-controller.service', 'meshstrata-controller.openrc']:
        shutil.copyfile(B17 / name, out / name)
    shutil.copyfile(ROOT / DOC, out / '入口说明.md')
    manifest = dict(Contract='meshstrata.controller-egress-service.v1', Profile='b16-egress-controller-v1', Status='local_candidate',
        ProductDigest=sha(B16 / 'roles/node/SHA256SUMS'), ControllerSHA256=sha(DELTA / 'meshstrata-controller'),
        ControllerDeltaSumsSHA256=sha(DELTA / 'SHA256SUMS'), RecoverySumsSHA256=sha(B16 / 'roles/recovery/SHA256SUMS'),
        OriginalB17SumsSHA256=sha(B17 / 'SHA256SUMS'), SourceDigest=sha(out / 'source-files.json'),
        Role='fresh controller-only / resumable both; no in-place upgrade; B18 empty-target data restore', Dirty=True,
        Trust='independently approved local review key; not production trust',
        SourceBase='exact signed B17 source inventory plus allowlisted adapter delta; original B16 dependencies',
        Build='CGO0 linux/amd64 mod=readonly p1 trimpath buildvcs=false buildid=; project lock and cached Go1.27.3',
        Roles={'controller': {'directory': str(DELTA), 'sha256': sha(DELTA / 'meshstrata-controller'), 'key_sha256': sha(DELTA / 'review-key.pub')},
               'node': {'directory': str(B16 / 'roles/node'), 'signed_index_sha256': sha(B16 / 'roles/node/SHA256SUMS'), 'key_sha256': sha(B16 / 'review-key.pub')},
               'recovery': {'directory': str(B16 / 'roles/recovery'), 'sha256': sha(B16 / 'roles/recovery/meshstrata-recovery'), 'key_sha256': sha(B16 / 'review-key.pub')}},
        RestoreContract='exact composite ControllerSHA256 + original B16 ReleaseSHA256/BuildCommit/AgentSHA256; old versions use original profiles',
        RestoredSystemServiceAdoption=False)
    dump(out / 'manifest.json', manifest)
    run(['openssl', 'pkey', '-in', key, '-pubout', '-out', out / 'review-key.pub'])
    names = ['controller-service.sh', 'meshstrata-service', 'meshstrata-controller.service', 'meshstrata-controller.openrc', '入口说明.md', 'source.tar.gz', 'source-files.json', 'manifest.json']
    (out / 'SHA256SUMS').write_text(''.join(sha(out / n) + '  ' + n + '\n' for n in names))
    run(['openssl', 'pkeyutl', '-sign', '-rawin', '-inkey', key, '-in', out / 'SHA256SUMS', '-out', out / 'SHA256SUMS.sig'])
    for path in out.rglob('*'):
        path.chmod(0o755 if path.is_dir() or path.name in ['controller-service.sh', 'meshstrata-service'] else 0o644)
    with tarfile.open(archive, 'x:gz', compresslevel=3) as t:
        t.add(out, arcname=out.name)
    prefix = ['sh', str(out / 'controller-service.sh'), '--trust-key', str(out / 'review-key.pub'), '--trust-key-sha256', sha(out / 'review-key.pub'), '--service-tool-sha256', sha(out / 'meshstrata-service')]
    trust = ['--product-dir', str(B16 / 'roles/node'), '--product-trust-key', str(B16 / 'review-key.pub'), '--product-trust-key-sha256', sha(B16 / 'review-key.pub'),
             '--controller-delta-dir', str(DELTA), '--controller-delta-trust-key', str(DELTA / 'review-key.pub'), '--controller-delta-trust-key-sha256', sha(DELTA / 'review-key.pub'),
             '--recovery-dir', str(B16 / 'roles/recovery'), '--recovery-trust-key', str(B16 / 'review-key.pub'), '--recovery-trust-key-sha256', sha(B16 / 'review-key.pub')]
    policy = ['--public-origin', 'https://127.0.0.1:18443', '--listen', '127.0.0.1:18443', '--control-origin', 'https://127.0.0.1:18444', '--control-listen', '127.0.0.1:18444', '--canary', '127.0.0.1:19001', '--tls-mode', 'local', '--approve-local-policy']
    actions = ['verify', 'status', 'health', 'start', 'stop', 'restart', 'recovery-keygen', 'backup', 'restore']
    commands = {action: prefix + [action] + trust for action in actions}
    commands.update(check_systemd=prefix + ['check-input'] + trust + policy + ['--platform', 'systemd'],
                    check_openrc=prefix + ['check-input'] + trust + policy + ['--platform', 'openrc'],
                    install_controller=prefix + ['install'] + trust + policy + ['--role', 'controller-only', '--admin-input-stdin'],
                    install_both_first=prefix + ['install'] + trust + policy + ['--role', 'both', '--admin-input-stdin'],
                    install_both_continue=prefix + ['install'] + trust + ['--role', 'both', '--node-input', '/private/node-setup.input', '--node-ca-file', '/private/control-ca.pem', '--node-ca-fingerprint', 'APPROVED_CONTROL_CA_DER_SHA256', '--api-endpoint', '127.0.0.1:18443', '--protect-endpoint', '127.0.0.1:18444'])
    commands['recovery-keygen'] += ['--output', '/separate-recovery-keys/profile.key']
    commands['backup'] += ['--key-file', '/separate-recovery-keys/profile.key', '--output', '/private-backups/controller.msb', '--ack-services-stopped']
    commands['restore'] += ['--input', '/private-backups/controller.msb', '--key-file', '/separate-recovery-keys/profile.key', '--target', '/srv/recovered-controller', '--ack-snapshot-boundary']
    handoff = dict(status='candidate_ready_light_checks_and_independent_deployment_acceptance_pending', directory=str(out), archive=str(archive),
        archive_sha256=sha(archive), archive_bytes=archive.stat().st_size, public_key_sha256=sha(out / 'review-key.pub'),
        service_tool_sha256=sha(out / 'meshstrata-service'), bootstrap_sha256=sha(out / 'controller-service.sh'), manifest_sha256=sha(out / 'manifest.json'),
        signed_index_sha256=sha(out / 'SHA256SUMS'), roles=manifest['Roles'], commands=commands,
        templates={n: sha(out / n) for n in ['meshstrata-controller.service', 'meshstrata-controller.openrc']},
        source_inventory_sha256=sha(out / 'source-files.json'), profiles={'new': manifest['RestoreContract'], 'old': 'RC4/B16 original Controller backups: original signed package + original recovery profile; no cross-profile upgrade'},
        scope=['fresh controller-only/both on Ubuntu/systemd and Alpine/OpenRC', 'same-addon repeat/resume and owned lifecycle', 'composite encrypted cold backup and nonexistent-target data restore; original UID and node paths'],
        unsupported=['in-place old B17 Controller upgrade/adoption', 'arbitrary Controller hash', 'restored data adoption as B17 system service', 'cross-schema/profile recovery', 'external T04'],
        original_egress_retest='scripts/integration/coreegress/RETEST-RESULT.md; 22.826580s; accepted byte hash unchanged',
        target_conditions={'install_free': 'Controller bytes + 48MiB; original B16 Node checks separate', 'temporary_free': '>=128MiB for small profile invocation and B18 validation; real archive size extra', 'memory': '>=384MiB available recommended for small case; not the archive size ceiling', 'secrets': 'admin bounded restricted stdin/hidden tty; existing page plan/enrollment_token0600; recovery key separate0700/0600 domain'},
        measured_build_space=space, build_tests='adapter go test + vet passed; cached frozen B17 production only; no host services/accounts, no Controller/Agent/Recovery build',
        service_restore_boundary='B18 empty-target data restore then original UID ordinary verified Controller/Agent CLI; not installed/restored system service',
        private_signing_key_excluded=True, all_original_packages_retained=True, created_at=datetime.datetime.now(datetime.timezone.utc).isoformat())
    hp = ROOT / '.local/core-egress-deploy-handoff.json'
    temp = hp.with_suffix('.json.tmp')
    dump(temp, handoff)
    temp.replace(hp)
    print(json.dumps({k: handoff[k] for k in ['directory', 'archive', 'archive_sha256', 'service_tool_sha256', 'public_key_sha256', 'measured_build_space']}, indent=2))


if __name__ == '__main__':
    main()
