#!/usr/bin/env python3
"""Build one Controller delta over immutable B16 bytes, without copying a worktree."""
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

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / '.local/b16rc-delivery/meshstrata-b16-local-rc1'
FROZEN = ROOT / '.local/b16rc/frozen-source'
WORK = ROOT / '.local/coreegress-product'
MODULE = 'github.com/nicccce/meshstrata'
DELTA = [
    'controller/internal/storage/queries/i03_gateway.sql',
    'controller/internal/storage/dbgen/i03_gateway.sql.go',
    'controller/internal/releases/egress_recovery_test.go',
    'documents/backend-delivery/CORE-EGRESS-RECOVERY.md',
    'scripts/release/package-egress-recovery.py',
]


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + '\n')


def run(args, **kwargs):
    return subprocess.check_output(list(map(str, args)), **kwargs)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--name', default='controller-egress-recovery-v1')
    parser.add_argument('--signing-key', required=True, type=Path)
    parser.add_argument('--build-time')
    args = parser.parse_args()
    assert args.name and all(c in 'abcdefghijklmnopqrstuvwxyz0123456789-' for c in args.name)
    key = args.signing_key.resolve()
    assert key.stat().st_mode & 0o077 == 0 and key.parent.stat().st_mode & 0o077 == 0
    out = ROOT / '.local/core-egress-release' / args.name
    archive = out.with_suffix('.tar.gz')
    assert not out.exists() and not archive.exists(), 'candidate paths are immutable'
    assert shutil.disk_usage(ROOT).free >= 100 * 1024**2, 'need 100 MiB free; do not delete other evidence'
    assert sha(BASE.with_suffix('.tar.gz')) == '48b58d2eb40d4cc5d5d14f0b33e6e0aded47084f67bad17b6baf10d3b462615e'
    assert sha(BASE / 'review-key.pub') == '9f76c35df648cd579e126ca5ec32bb39aeeb18c14d0c856258588b5c0e2e2678'
    assert sha(BASE / 'meshstrata-rc') == '01c71833067fc3e2953be82460600c0e3e01bedf81d81bde2ac7ee16a0bbbcf2'
    run(['openssl', 'pkeyutl', '-verify', '-rawin', '-pubin', '-inkey', BASE / 'review-key.pub', '-in', BASE / 'SHA256SUMS', '-sigfile', BASE / 'SHA256SUMS.sig'])
    subprocess.run(['sha256sum', '--check', '--quiet', 'SHA256SUMS'], cwd=BASE, check=True)
    inventory = json.loads((BASE / 'roles/node/source-files.json').read_text())
    assert all(sha(FROZEN / n) == h for n, h in inventory.items()), 'frozen B16 source changed'
    out.mkdir(mode=0o755, parents=True)
    for name in DELTA:
        dest = out / 'source/delta' / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, dest)
    production = 'controller/internal/storage/dbgen/i03_gateway.sql.go'
    assert sha(out / 'source/delta' / production) != inventory[production]
    merged = dict(inventory)
    merged[production] = sha(out / 'source/delta' / production)
    write_json(out / 'source/product-files.json', merged)
    digest = sha(out / 'source/product-files.json')
    origin = json.loads((BASE / 'source/provenance.json').read_text())
    commit = origin['base_commit'] + '+working-tree.' + digest[:16]
    now = args.build_time or datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    version = 'i04-egress-recovery-' + args.name
    overlay = {'Replace': {str(FROZEN / production): str(out / 'source/delta' / production)}}
    write_json(WORK / (args.name + '-build-overlay.json'), overlay)
    flags = ' '.join('-X ' + MODULE + '/internal/buildinfo.' + k + '=' + v for k, v in [
        ('Version', version), ('Commit', commit), ('BuildTime', now)])
    env = dict(os.environ, CGO_ENABLED='0', GOMAXPROCS='1', GOOS='linux', GOARCH='amd64', GOTOOLCHAIN='local',
               GOPROXY='off', GOSUMDB='off', GOCACHE=str(ROOT / '.local/cache/go'))
    # Only transient compiler scratch goes to our own small tmp directory.
    with tempfile.TemporaryDirectory(prefix='meshstrata-egress-build-') as scratch:
        env['GOTMPDIR'] = scratch
        build = ['flock', '-w', '40', ROOT / '.local/cache/backend-check.lock', 'go', '-C', FROZEN, 'build',
                 '-overlay=' + str(WORK / (args.name + '-build-overlay.json')), '-mod=readonly', '-p', '1',
                 '-trimpath', '-buildvcs=false', '-ldflags=' + flags, '-o', out / 'meshstrata-controller', './controller/cmd']
        subprocess.run(list(map(str, build)), env=env, check=True)
    assert all(sha(FROZEN / n) == h for n, h in inventory.items())
    shutil.copyfile(ROOT / 'documents/backend-delivery/CORE-EGRESS-RECOVERY.md', out / '说明.md')
    manifest = dict(contract='meshstrata.controller-egress-recovery.delta.v1', status='local_test_candidate',
                    production_trust=False, version=version, build_commit=commit, dirty=True, build_time=now,
                    source_inventory_sha256=digest, base_archive_sha256=sha(BASE.with_suffix('.tar.gz')),
                    base_source_digest=origin['source_digest'], base_directory=str(BASE), frozen_source=str(FROZEN),
                    changed_product_files=[production], schema_change=False, install_or_upgrade_supported=False,
                    backup_binding='No new B18 profile; use original version/tool for original backups. Do not patch signed packages.',
                    runtime=dict(controller_sha256=sha(out / 'meshstrata-controller'),
                                 agent_sha256=sha(BASE / 'roles/node/meshstrata-agent'),
                                 mihomo_sha256=sha(BASE / 'roles/node/mihomo'),
                                 ui_manifest_sha256=sha(BASE / 'ui/frontend-manifest.json')),
                    build=dict(go_version=run(['go', 'version']).decode().strip(), ldflags=flags,
                               args=[str(x) for x in build[4:]], env={k: env[k] for k in ['CGO_ENABLED', 'GOMAXPROCS', 'GOOS', 'GOARCH', 'GOTOOLCHAIN', 'GOPROXY', 'GOSUMDB']}),
                    delta={n: sha(out / 'source/delta' / n) for n in DELTA})
    write_json(out / 'manifest.json', manifest)
    run(['openssl', 'pkey', '-in', key, '-pubout', '-out', out / 'review-key.pub'])
    files = sorted(p.relative_to(out).as_posix() for p in out.rglob('*') if p.is_file() and p.name != 'review-key.pub')
    (out / 'SHA256SUMS').write_text(''.join(sha(out / n) + '  ' + n + '\n' for n in files))
    run(['openssl', 'pkeyutl', '-sign', '-rawin', '-inkey', key, '-in', out / 'SHA256SUMS', '-out', out / 'SHA256SUMS.sig'])
    run(['openssl', 'pkeyutl', '-verify', '-rawin', '-pubin', '-inkey', out / 'review-key.pub', '-in', out / 'SHA256SUMS', '-sigfile', out / 'SHA256SUMS.sig'])
    subprocess.run(['sha256sum', '--check', '--quiet', 'SHA256SUMS'], cwd=out, check=True)
    with tarfile.open(archive, 'x:gz', compresslevel=3) as tar:
        tar.add(out, arcname=out.name)
    handoff = json.loads((ROOT / '.local/core-egress-recovery-handoff.json').read_text())
    handoff.update(status='controller_delta_ready_for_independent_same_intent_runtime_retest', product_patch=True,
                   repackaged=False, new_candidate=dict(directory=str(out), archive=str(archive), archive_sha256=sha(archive),
                   archive_bytes=archive.stat().st_size, controller_sha256=sha(out / 'meshstrata-controller'),
                   manifest_sha256=sha(out / 'manifest.json'), public_key=str(out / 'review-key.pub'),
                   public_key_sha256=sha(out / 'review-key.pub'), sums_sha256=sha(out / 'SHA256SUMS'),
                   version=version, source_digest=digest, build_commit=commit, full_release=False))
    handoff['commands'] = dict(
        verify_signature=['openssl', 'pkeyutl', '-verify', '-rawin', '-pubin', '-inkey', str(out / 'review-key.pub'), '-in', str(out / 'SHA256SUMS'), '-sigfile', str(out / 'SHA256SUMS.sig')],
        verify_files={'cwd': str(out), 'argv': ['sha256sum', '--check', '--quiet', 'SHA256SUMS']},
        version=[str(out / 'meshstrata-controller'), 'version'],
        isolated_controller=[str(out / 'meshstrata-controller'), 'run', '-config', '/OWN-PRIVATE-TARGET/controller.json'])
    handoff['deployment_boundary'] = manifest['backup_binding']
    handoff['retest_conditions'] = ['new independent target and fresh identities; original B16 Agent/Mihomo unchanged',
        'candidate Controller starts before scenario; no process restart between DELETE and confirmation',
        'exact historical failure prerequisite durably captured before restoring same exit only',
        'same original operation and subjects; successor task/generation allowed; no DELETE replay or SQL writes',
        'revoked identity denied, survivor forwards, original shared refs kept, final resources genuinely released',
        'independent runtime retest pending; no external T04 or original R05 fail-to-pass claim']
    write_json(ROOT / '.local/core-egress-recovery-handoff.json', handoff)
    print(json.dumps(handoff['new_candidate'], indent=2))


if __name__ == '__main__':
    main()
