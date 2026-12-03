#!/usr/bin/env python3
"""Freeze BUSY-page UI over accepted B16/egress source; build only changed roles.

Stages are immutable and independently resumable. No frontend build, dependency
download, full worktree copy, host install, or historical artifact modification.
"""
import argparse
import datetime
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import tarfile
import tempfile
import threading

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / '.local/observe-fix-release/v1'
WORK = ROOT / '.local/observe-fix-build/v1'
HANDOFF = ROOT / '.local/offline-media-observe-fix-handoff.json'
B16 = ROOT / '.local/b16rc-delivery/meshstrata-b16-local-rc1'
FROZEN = ROOT / '.local/b16rc/frozen-source'
OLD = ROOT / '.local/core-egress-release/controller-egress-recovery-v1'
SERVICE = Path('/tmp/meshstrata-egress-deploy-delivery/egress-service-profile-v1')
B17SOURCE = ROOT / '.local/b17/source'
CONTROLLER = OUT / 'controller-observe-fix-v1'
ADAPTER = OUT / 'egress-service-observe-fix-v1'
PROFILE = 'b16-egress-observe-fix-v1'
UI_COMMIT = 'edd40fe201162a512ecb675148dae3edc80d1627'
UI_MANIFEST = ROOT / '.local/i04b09/observation-busy/compiled-manifest.json'
UI_PIN = '6559eb16fbf401c0627d0fa92610dfce2bcf4802e2be85c273fa19d231315ebd'
KEY = 'd3c3ca788f1da85dfbf1c15eca6f136527c78a2ae948f076310464acfb1f0781'
SERVICE_KEY = 'f81c8216fc051173ff492e8c513dc7e8cfce883730e6332417f13c6cebdb4a14'
S_NAMES = ['controller-service.sh', 'meshstrata-service', 'meshstrata-controller.service',
           'meshstrata-controller.openrc', '入口说明.md', 'source.tar.gz', 'source-files.json', 'manifest.json']
PRODUCTION = 'controller/internal/storage/dbgen/i03_gateway.sql.go'


def sha(p):
    h = hashlib.sha256()
    with Path(p).open('rb') as f:
        for b in iter(lambda: f.read(128 << 10), b''):
            h.update(b)
    return h.hexdigest()


def dump(p, value):
    Path(p).write_text(json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + '\n')


def run(args, **kw):
    return subprocess.check_output(list(map(str, args)), **kw)


def checkpoint(stage, **fields):
    h = json.loads(HANDOFF.read_text())
    h.update(stage=stage, **fields)
    h['generated_files'] = [str(p) for p in sorted(OUT.rglob('*')) if p.is_file()] if OUT.exists() else []
    h['updated_utc'] = datetime.datetime.now(datetime.timezone.utc).isoformat()
    tmp = HANDOFF.with_suffix('.json.tmp')
    dump(tmp, h)
    tmp.replace(HANDOFF)


def signed(folder, pin, index=None):
    assert sha(folder / 'review-key.pub') == pin
    if index:
        assert sha(folder / 'SHA256SUMS') == index
    run(['openssl', 'pkeyutl', '-verify', '-rawin', '-pubin', '-inkey', folder / 'review-key.pub',
         '-in', folder / 'SHA256SUMS', '-sigfile', folder / 'SHA256SUMS.sig'])
    run(['sha256sum', '-c', 'SHA256SUMS'], cwd=folder)


def sign(folder, key, pin, names):
    assert key.is_file() and key.stat().st_mode & 0o077 == 0 and key.parent.stat().st_mode & 0o077 == 0
    run(['openssl', 'pkey', '-in', key, '-pubout', '-out', folder / 'review-key.pub'])
    assert sha(folder / 'review-key.pub') == pin, 'wrong independently approved local review key'
    (folder / 'SHA256SUMS').write_text(''.join(sha(folder / n) + '  ' + n + '\n' for n in names))
    run(['openssl', 'pkeyutl', '-sign', '-rawin', '-inkey', key, '-in', folder / 'SHA256SUMS', '-out', folder / 'SHA256SUMS.sig'])
    for p in folder.rglob('*'):
        p.chmod(0o755 if p.is_dir() or p.name in ['meshstrata-controller', 'meshstrata-service', 'controller-service.sh'] else 0o644)
    signed(folder, pin)
    archive = folder.with_suffix('.tar.gz')
    with tarfile.open(archive, 'x:gz', compresslevel=3) as t:
        t.add(folder, arcname=folder.name)
    return dict(directory=str(folder), archive=str(archive), archive_sha256=sha(archive),
                manifest_sha256=sha(folder / 'manifest.json'), signed_index_sha256=sha(folder / 'SHA256SUMS'),
                public_key_sha256=pin, archive_bytes=archive.stat().st_size)


def build(source, overlay, target, output, flags, log):
    # Read immutable old cache data through links; never expand shared root cache.
    spec = importlib.util.spec_from_file_location('old_packager', ROOT / 'scripts/release/package-egress-deploy.py')
    old = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(old)
    space = dict(root_before=shutil.disk_usage(ROOT).free, tmp_before=shutil.disk_usage('/tmp').free)
    assert space['root_before'] > 90 << 20 and space['tmp_before'] > 220 << 20
    with tempfile.TemporaryDirectory(prefix='observe-fix-build-') as tmp:
        tmp = Path(tmp)
        old.clone_cache_index(tmp / 'cache')
        (tmp / 'scratch').mkdir()
        env = dict(os.environ, CGO_ENABLED='0', GOMAXPROCS='1', GOOS='linux', GOARCH='amd64',
                   GOTOOLCHAIN='local', GOPROXY='off', GOSUMDB='off', GOCACHE=str(tmp / 'cache'), GOTMPDIR=str(tmp / 'scratch'))
        argv = ['flock', '-w', '40', ROOT / '.local/cache/backend-check.lock', 'go', '-C', source,
                *target, '-overlay=' + str(overlay), '-mod=readonly', '-p', '1']
        if output:
            argv += ['-trimpath', '-buildvcs=false', '-ldflags=' + flags, '-o', output]
        argv += ['./controller/cmd' if source == FROZEN else './installer/controller-service']
        stop = threading.Event()
        with log.open('wb') as f:
            proc = subprocess.Popen(list(map(str, argv)), env=env, stdout=f, stderr=subprocess.STDOUT, start_new_session=True)
            def monitor():
                while not stop.wait(.2):
                    for label, path, reserve in [('root', ROOT, 64 << 20), ('tmp', Path('/tmp'), 24 << 20)]:
                        free = shutil.disk_usage(path).free
                        space['minimum_' + label + '_free'] = min(space.get('minimum_' + label + '_free', free), free)
                        if free < reserve and proc.poll() is None:
                            space['stopped_low_space'] = label
                            os.killpg(proc.pid, signal.SIGTERM)
            thread = threading.Thread(target=monitor)
            thread.start()
            try:
                assert proc.wait() == 0, 'isolated build failed; see ' + str(log)
            finally:
                stop.set()
                thread.join()
        return dict(argv=[str(x) for x in argv], go_version=run(['go', 'version']).decode().strip(), space=space,
                    ldflags=flags, locks='original go.mod/go.sum, mod=readonly, GOPROXY/GOSUMDB off; private cache')


def controller(key):
    assert not CONTROLLER.exists(), 'immutable candidate; resume at next stage'
    assert sha(B16.with_suffix('.tar.gz')) == '48b58d2eb40d4cc5d5d14f0b33e6e0aded47084f67bad17b6baf10d3b462615e'
    signed(B16, '9f76c35df648cd579e126ca5ec32bb39aeeb18c14d0c856258588b5c0e2e2678')
    signed(OLD, KEY, 'a53228cfea91e3b00c4e4f2d57dff5716f6b55f80558567bb3b1d6111d1be6ce')
    assert sha(UI_MANIFEST) == UI_PIN
    inventory = json.loads((B16 / 'roles/node/source-files.json').read_text())
    assert all(sha(FROZEN / n) == h for n, h in inventory.items())
    CONTROLLER.mkdir(parents=True)
    work = WORK / 'controller'
    work.mkdir(parents=True)
    ui = work / 'frontend'
    ui.mkdir()
    ui_inv = json.loads(UI_MANIFEST.read_text())
    assert {p.relative_to(ROOT / 'controller/internal/webui/dist').as_posix() for p in (ROOT / 'controller/internal/webui/dist').rglob('*') if p.is_file()} == set(ui_inv)
    for n, h in ui_inv.items():
        src = ROOT / 'controller/internal/webui/dist' / n
        assert sha(src) == h
        dest = ui / n
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dest)
    shutil.copyfile(UI_MANIFEST, CONTROLLER / 'frontend-manifest.json')
    replace = {str(FROZEN / PRODUCTION): str(OLD / 'source/delta' / PRODUCTION)}
    merged = {n: h for n, h in inventory.items() if not n.startswith('controller/internal/webui/dist/')}
    merged[PRODUCTION] = sha(OLD / 'source/delta' / PRODUCTION)
    old_ui = {n.removeprefix('controller/internal/webui/dist/') for n in inventory if n.startswith('controller/internal/webui/dist/')}
    for n in old_ui | set(ui_inv):
        original = str(FROZEN / 'controller/internal/webui/dist' / n)
        replace[original] = str(ui / n) if n in ui_inv else ''
    merged.update({'controller/internal/webui/dist/' + n: h for n, h in ui_inv.items()})
    dump(CONTROLLER / 'source-files.json', merged)
    overlay = work / 'overlay.json'
    dump(overlay, dict(Replace=replace))
    with tarfile.open(CONTROLLER / 'frontend.tar.gz', 'x:gz') as t:
        for n in sorted(ui_inv):
            t.add(ui / n, arcname=n, recursive=False)
    # Store only the frontend source and accepted backend delta; unchanged source
    # remains in the original signed B16 package, never a copy of this worktree.
    frontend_source = {}
    with tarfile.open(CONTROLLER / 'source.tar.gz', 'x:gz') as t:
        t.add(OLD / 'source/delta' / PRODUCTION, arcname=PRODUCTION)
        for line in run(['git', 'ls-tree', '-r', UI_COMMIT, '--', 'controller/web']).decode().splitlines():
            meta, name = line.split('\t')
            obj = meta.split()[2]
            src = ROOT / name
            data = src.read_bytes()
            assert hashlib.sha1(b'blob ' + str(len(data)).encode() + b'\0' + data).hexdigest() == obj, name
            frontend_source[name] = sha(src)
            t.add(src, arcname=name, recursive=False)
    dump(CONTROLLER / 'frontend-source-files.json', frontend_source)
    version = 'i04-observe-fix-controller-v1'
    commit = '5017722fda7b5f7b6623829da21b4ca62a2570aa+working-tree.' + sha(CONTROLLER / 'source-files.json')[:16]
    now = datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    flags = ' '.join('-X github.com/nicccce/meshstrata/internal/buildinfo.' + k + '=' + v for k, v in [('Version', version), ('Commit', commit), ('BuildTime', now)])
    info = build(FROZEN, overlay, ['build'], CONTROLLER / 'meshstrata-controller', flags, work / 'build.log')
    assert all(sha(FROZEN / n) == h for n, h in inventory.items())
    dump(CONTROLLER / 'manifest.json', dict(contract='meshstrata.controller-egress-recovery.delta.v1', version=version,
        status='local_rc_candidate', production_trust=False, dirty=True, build_commit=commit, build_time=now,
        frontend_commit=UI_COMMIT, frontend_manifest_sha256=UI_PIN, frontend_index_sha256=ui_inv['index.html'],
        frontend_source_inventory_sha256=sha(CONTROLLER / 'frontend-source-files.json'), source_inventory_sha256=sha(CONTROLLER / 'source-files.json'),
        source_base='exact original signed B16 inventory + accepted egress query delta + compiled BUSY UI; no moving backend',
        backend_base_controller_sha256=sha(OLD / 'meshstrata-controller'), backend_delta_sha256=merged[PRODUCTION],
        base_archive_sha256=sha(B16.with_suffix('.tar.gz')), schema_change=False, profile=PROFILE,
        recovery_binding='New ControllerSHA256 + original B16 product/Agent/Recovery; old backups retain original profile',
        controller_sha256=sha(CONTROLLER / 'meshstrata-controller'), build=info))
    result = sign(CONTROLLER, key, KEY, sorted(p.name for p in CONTROLLER.iterdir() if p.is_file()))
    result.update(controller_sha256=sha(CONTROLLER / 'meshstrata-controller'), version=version, build_commit=commit,
                  frontend_manifest_sha256=UI_PIN, frontend_index_sha256=ui_inv['index.html'])
    checkpoint('controller_signed', controller=result, next_step='build and sign exact new service/recovery profile')
    shutil.rmtree(work)  # Only this invocation's own UI build snapshot.


def adapter(key):
    assert not ADAPTER.exists(), 'immutable candidate; resume at next stage'
    signed(CONTROLLER, KEY)
    signed(SERVICE, SERVICE_KEY, 'f4ee673f8ad6f58b9f37de5e20ac1dee6faa9f216f96d3b834a8d513b0f4b24b')
    baseline = json.loads((ROOT / '.local/b17-release/controller-service-v1/source-files.json').read_text())
    assert all(sha(B17SOURCE / n) == h for n, h in baseline.items())
    ADAPTER.mkdir(parents=True)
    work = WORK / 'service'
    work.mkdir(parents=True)
    inventory = json.loads((SERVICE / 'source-files.json').read_text())
    guide = 'documents/deployment/OFFLINE-MEDIA-OBSERVE-FIX.md'
    inventory[guide] = sha(ROOT / guide)
    inventory['scripts/release/package-observe-fix.py'] = sha(Path(__file__))
    replacement = {
        'ec73363b491a4d4817489138148d147e4a5ca6ffad6de617d9e5168fca56d4d0': sha(CONTROLLER / 'meshstrata-controller'),
        'a53228cfea91e3b00c4e4f2d57dff5716f6b55f80558567bb3b1d6111d1be6ce': sha(CONTROLLER / 'SHA256SUMS'),
        'e5319a49f9d2d7c55471e7ca06ffc4180d4f901f65f6acda9e7e612d2e549f2b': sha(CONTROLLER / 'manifest.json'),
        'b16-egress-controller-v1': PROFILE}
    overlays = {}
    with tarfile.open(SERVICE / 'source.tar.gz', 'r:gz') as t:
        for leaf in ['main.go', 'trust.go', 'profile.go', 'profile_test.go']:
            n = 'installer/controller-service/' + leaf
            data = t.extractfile(n).read()
            assert hashlib.sha256(data).hexdigest() == inventory[n]
            text = data.decode()
            for old, new in replacement.items():
                text = text.replace(old, new)
            dest = work / leaf
            dest.write_text(text)
            inventory[n] = sha(dest)
            overlays[str(B17SOURCE / n)] = str(dest)
    overlay = work / 'overlay.json'
    dump(overlay, dict(Replace=overlays))
    tests = {}
    for action in ['test', 'vet', 'build']:
        tests[action] = build(B17SOURCE, overlay, [action], ADAPTER / 'meshstrata-service' if action == 'build' else None,
                              '-buildid=', work / (action + '.log'))
    dump(ADAPTER / 'source-files.json', inventory)
    with tarfile.open(ADAPTER / 'source.tar.gz', 'x:gz') as t:
        for n, path in overlays.items():
            t.add(path, arcname=Path(n).relative_to(B17SOURCE).as_posix())
        for leaf in ['test.log', 'vet.log', 'build.log']:
            t.add(work / leaf, arcname='checks/' + leaf)
        t.add(ROOT / guide, arcname=guide)
        t.add(Path(__file__), arcname='scripts/release/package-observe-fix.py')
    for n in ['controller-service.sh', 'meshstrata-controller.service', 'meshstrata-controller.openrc']:
        shutil.copyfile(SERVICE / n, ADAPTER / n)
    shutil.copyfile(ROOT / 'documents/deployment/OFFLINE-MEDIA-OBSERVE-FIX.md', ADAPTER / '入口说明.md')
    manifest = json.loads((SERVICE / 'manifest.json').read_text())
    manifest.update(Profile=PROFILE, ControllerSHA256=sha(CONTROLLER / 'meshstrata-controller'),
        ControllerDeltaSumsSHA256=sha(CONTROLLER / 'SHA256SUMS'), SourceDigest=sha(ADAPTER / 'source-files.json'),
        SourceBase='exact signed egress-service-profile-v1 + compiled new Controller/index/manifest pins and profile name only',
        OriginalServiceSumsSHA256=sha(SERVICE / 'SHA256SUMS'), BuildChecks=tests)
    manifest['Roles']['controller'] = dict(directory=CONTROLLER.name, sha256=sha(CONTROLLER / 'meshstrata-controller'), key_sha256=KEY)
    dump(ADAPTER / 'manifest.json', manifest)
    result = sign(ADAPTER, key, SERVICE_KEY, S_NAMES)
    result.update(service_tool_sha256=sha(ADAPTER / 'meshstrata-service'), bootstrap_sha256=sha(ADAPTER / 'controller-service.sh'),
                  templates={n: sha(ADAPTER / n) for n in ['meshstrata-controller.service', 'meshstrata-controller.openrc']})
    checkpoint('service_signed', service=result, next_step='freeze new entry pins and assemble independent portable medium')
    shutil.rmtree(work)


def entry():
    h = json.loads(HANDOFF.read_text())
    signed(CONTROLLER, KEY, h['controller']['signed_index_sha256'])
    signed(ADAPTER, SERVICE_KEY, h['service']['signed_index_sha256'])
    old = ROOT / 'scripts/release/offline-media/media.sh'
    assert sha(old) == 'baffa2123172e3804853721d5945e4e652dd2c9fd21cfb0a461efe954c684dc1'
    text = old.read_text()
    for previous, current in {
        'controller-egress-recovery-v1': CONTROLLER.name, 'egress-service-profile-v1': ADAPTER.name,
        'b16-egress-controller-v1': PROFILE,
        'ec73363b491a4d4817489138148d147e4a5ca6ffad6de617d9e5168fca56d4d0': h['controller']['controller_sha256'],
        '83a82e2eff609dadb61858557081997512460145a6905fb85e0a813adbe6ac4b': h['service']['service_tool_sha256'],
    }.items():
        assert previous in text
        text = text.replace(previous, current)
    dest = ROOT / 'scripts/release/offline-media/observe-fix'
    assert not (dest / 'media.sh').exists() and not (dest / 'profile.json').exists()
    dest.mkdir(parents=True, exist_ok=True)
    (dest / 'media.sh').write_text(text)
    dump(dest / 'profile.json', {
        'profile': PROFILE,
        'b16_archive': dict(directory=B16.name, archive_sha256='48b58d2eb40d4cc5d5d14f0b33e6e0aded47084f67bad17b6baf10d3b462615e'),
        'controller_archive': dict(directory=CONTROLLER.name, archive_sha256=h['controller']['archive_sha256']),
        'service_archive': dict(directory=ADAPTER.name, archive_sha256=h['service']['archive_sha256']),
        'entry_sha256': sha(dest / 'media.sh'), 'controller_sha256': h['controller']['controller_sha256'],
        'service_tool_sha256': h['service']['service_tool_sha256'],
    })
    checkpoint('entry_frozen', entry_sha256=sha(dest / 'media.sh'), profile_source=str(dest / 'profile.json'),
               next_step='prepare independent medium, verify real served UI and exact-profile cold recovery')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('stage', choices=['controller', 'service', 'entry'])
    p.add_argument('--signing-key', type=Path)
    a = p.parse_args()
    assert shutil.disk_usage(ROOT).free > 120 << 20
    if a.stage == 'entry':
        entry()
    elif a.stage == 'controller':
        assert a.signing_key
        controller(a.signing_key.resolve())
    else:
        assert a.signing_key
        adapter(a.signing_key.resolve())


if __name__ == '__main__':
    main()
