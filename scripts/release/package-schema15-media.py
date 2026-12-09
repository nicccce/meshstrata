#!/usr/bin/env python3
"""Immutable local first-install profile; reuse cold roles, rebuild UI Controller/service.

Uses fresh development trust, fixed signed inputs, a bounded executable work mount,
and resumable stages. Does not install services, upgrade, modify recovery recipes,
download dependencies, overwrite historical candidates or publish externally.
"""
import argparse
import datetime
import hashlib
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import tarfile
import threading
import signal

ROOT = Path(__file__).resolve().parents[2]
MODULE = 'github.com/nicccce/meshstrata'
PROFILE = 'b16-schema15-install-dev1'
UI_COMMIT = 'cd9af68d0d9087be816e99ea14943fe890dc7fbb'
INPUT_KEY = 'e4b544d929fd8de4e97831fee53c224f605a4f269238d8a1e5ce50609d461cb9'
INPUT_NODE = 'c9d37a1dbb90374b35c3e03da48cdc68c49e5c30e06127cdfa112ae7af82910d'
INPUT_RECOVERY = '3b7ea02dc7ae0a140bf1a815a9301f8575514ca6f2fcf4e0cf5e7f5538976f6f'
INSTALLER = 'dfc7704d2a4f6fdcfbcb956e081f7b37539972601522adbc0c4ea448e34509ad'
AGENT = '0c6e2d4e436bfa8f16bb9b51090eff1b79038d8c9ffa541a7e86465b73ffb59e'
RECOVERY = 'a9b1ab4a944f6a1aaae60d4757ec0c8797fb6278f731180412f7052ddba600be'
NODE_FILES = ['install.sh', 'meshstrata-installer', 'meshstrata-agent', 'meshstrata-controller', 'mihomo', 'meshstrata-node.service', 'meshstrata-node.openrc', 'manifest.json', 'source-files.json', 'source.tar.gz', 'README.md']
SERVICE_FILES = ['controller-service.sh', 'meshstrata-service', 'meshstrata-controller.service', 'meshstrata-controller.openrc', '入口说明.md', 'source.tar.gz', 'source-files.json', 'manifest.json']


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode()


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(encoded(value))


def run(args, **kwargs):
    return subprocess.check_output(list(map(str, args)), **kwargs)


def signed(folder, pin, expected=None):
    assert sha(folder / 'review-key.pub') == pin
    if expected:
        assert sha(folder / 'SHA256SUMS') == expected
    run(['openssl', 'pkeyutl', '-verify', '-rawin', '-pubin', '-inkey', folder / 'review-key.pub', '-in', folder / 'SHA256SUMS', '-sigfile', folder / 'SHA256SUMS.sig'], stderr=subprocess.PIPE)
    seen = set()
    for line in (folder / 'SHA256SUMS').read_text().splitlines():
        digest, name = line.split('  ', 1)
        assert name not in seen and not Path(name).is_absolute() and '..' not in Path(name).parts
        seen.add(name)
        assert not (folder / name).is_symlink() and sha(folder / name) == digest, name


class Release:
    def __init__(self, work):
        self.base = work
        self.work, self.media = work / 'work', work / 'media'
        self.private = work / 'private'
        self.key = self.private / 'review.pem'
        self.node, self.recovery, self.service = [self.media / 'roles' / role for role in ['node', 'recovery', 'service']]
        self.handoff = json.loads((ROOT / '.local/b16-recovery-ready.json').read_text())
        self.old_node = Path(self.handoff['release15']['directory'])
        self.old_rec = Path(self.handoff['recovery_package']['directory'])
        self.env = dict(os.environ, CGO_ENABLED='0', GOMAXPROCS='1', GOOS='linux', GOARCH='amd64', GOTOOLCHAIN='local', GOPROXY='off', GOSUMDB='off', GOCACHE=str(self.work / 'cache'), GOTMPDIR=str(self.work / 'scratch'), TMPDIR=str(self.work / 'runtime'))
        assert work.is_absolute() and str(work).startswith('/tmp/b16-log-policy-schema15-')
        assert self.work.is_dir() and self.media.is_dir() and self.private.stat().st_mode & 0o077 == 0

    def trust(self):
        if not self.key.exists():
            run(['openssl', 'genpkey', '-algorithm', 'ED25519', '-out', self.key], stderr=subprocess.PIPE)
            self.key.chmod(0o600)
        assert not self.key.is_symlink() and self.key.stat().st_mode & 0o077 == 0
        public = run(['openssl', 'pkey', '-in', self.key, '-pubout'], stderr=subprocess.PIPE)
        (self.work / 'review-key.pub').write_bytes(public)
        return sha(self.work / 'review-key.pub')

    def sign(self, folder, names):
        (folder / 'review-key.pub').write_bytes((self.work / 'review-key.pub').read_bytes())
        (folder / 'SHA256SUMS').write_text(''.join(sha(folder / name) + '  ' + name + '\n' for name in names))
        run(['openssl', 'pkeyutl', '-sign', '-rawin', '-inkey', self.key, '-in', folder / 'SHA256SUMS', '-out', folder / 'SHA256SUMS.sig'], stderr=subprocess.PIPE)
        signed(folder, self.trust())

    def build(self, source, target, output, flags='', action='build', label=None):
        assert shutil.disk_usage(self.base).free > 128 << 20, 'reserve own work mount; do not delete QA inputs'
        args = ['flock', '-w', '120', ROOT / '.local/cache/backend-check.lock', 'go', action, '-mod=readonly', '-p', '1']
        if action == 'build':
            args += ['-trimpath', '-buildvcs=false', '-ldflags=' + flags, '-o', output]
        args += [target]
        stop = threading.Event()
        minimum = {'work': shutil.disk_usage(self.base).free}
        with (self.work / ((label or action) + '.log')).open('wb') as log:
            proc = subprocess.Popen(list(map(str, args)), cwd=source, env=self.env, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
            def watch():
                while not stop.wait(.2):
                    free = shutil.disk_usage(self.base).free
                    minimum['work'] = min(minimum['work'], free)
                    if free < 48 << 20 and proc.poll() is None:
                        os.killpg(proc.pid, signal.SIGTERM)
            monitor = threading.Thread(target=watch)
            monitor.start()
            try:
                assert proc.wait() == 0, 'failed ' + str(args) + '; see owned log'
            finally:
                stop.set()
                monitor.join()
        write(self.work / ((label or action) + '-check.json'), dict(argv=list(map(str, args)), minimum_free_bytes=minimum, source=str(source), exit_code=0))

    def roles(self):
        pin = self.trust()
        signed(self.old_node, INPUT_KEY, INPUT_NODE)
        signed(self.old_rec, INPUT_KEY, INPUT_RECOVERY)
        assert sha(self.old_node / 'meshstrata-agent') == AGENT and sha(self.old_node / 'meshstrata-installer') == INSTALLER
        assert sha(self.old_rec / 'meshstrata-recovery') == RECOVERY
        assert not self.node.exists() and not self.recovery.exists(), 'immutable stage; use a new candidate'
        frontend = self.work / 'frontend'
        assert (frontend / 'index.html').is_file()
        assets = {str(p.relative_to(frontend)): sha(p) for p in sorted(frontend.rglob('*')) if p.is_file()}
        web_source = {}
        for line in run(['git', 'ls-tree', '-r', UI_COMMIT, '--', 'controller/web'], cwd=ROOT).decode().splitlines():
            meta, name = line.split('\t')
            raw = (ROOT / name).read_bytes()
            assert hashlib.sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest() == meta.split()[2], name
            web_source[name] = hashlib.sha256(raw).hexdigest()
        assert web_source, 'UI commit inventory absent'
        write(self.work / 'frontend-source.json', dict(commit=UI_COMMIT, files=web_source, compiled=assets))
        source = self.work / 'node-source'
        source.mkdir(mode=0o700)
        inventory = json.loads((self.old_node / 'source-files.json').read_text())
        with tarfile.open(self.old_node / 'source.tar.gz') as archive:
            members = archive.getmembers()
            assert len(members) == len(inventory)
            seen = set()
            for member in members:
                name = member.name
                assert member.isfile() and name in inventory and name not in seen and not Path(name).is_absolute() and '..' not in Path(name).parts
                seen.add(name)
                raw = archive.extractfile(member).read()
                assert hashlib.sha256(raw).hexdigest() == inventory[name]
                if name.startswith('controller/internal/webui/dist/'):
                    continue
                path = source / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(raw)
        inventory = {n: h for n, h in inventory.items() if not n.startswith('controller/internal/webui/dist/')}
        def freeze(name, path):
            dest = source / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, dest)
            inventory[name] = sha(dest)
        for name in assets:
            freeze('controller/internal/webui/dist/' + name, frontend / name)
        for name in web_source:
            freeze(name, ROOT / name)
        for name in ['scripts/release/package-schema15-media.py', 'scripts/release/schema15-media/media.sh.in', 'scripts/release/schema15-media/guide.md']:
            freeze(name, ROOT / name)
        assert len([n for n in inventory if n.startswith('controller/internal/storage/migrations/')]) == 15
        # Preserve the Agent/Installer's exact origin separately from the new
        # assembly and rebuilt Controller. No inherited dev binary is relabeled.
        provenance = dict(profile=PROFILE, production_trust=False, ui_commit=UI_COMMIT,
            old_node_index=INPUT_NODE, old_recovery_index=INPUT_RECOVERY, reused_agent_sha256=AGENT,
            reused_installer_sha256=INSTALLER, reused_recovery_sha256=RECOVERY,
            agent_buildinfo=json.loads(run([self.old_node / 'meshstrata-agent', 'version'])),
            recovery_buildinfo=json.loads(run([self.old_rec / 'meshstrata-recovery', 'version'])),
            source_note='Exact previously signed Node source; replace only compiled UI, add matching cd9af68 frontend source and this recipe. Controller rebuilt, inherited Agent/Installer/Recovery actual identities retained.')
        write(source / 'first-install-provenance.json', provenance)
        inventory['first-install-provenance.json'] = sha(source / 'first-install-provenance.json')
        source_raw = encoded(inventory)
        digest = hashlib.sha256(source_raw).hexdigest()
        base = run(['git', 'rev-parse', 'HEAD'], cwd=ROOT).decode().strip()
        commit = base + '+working-tree.' + digest[:16]
        now = datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
        flags = ' '.join('-X ' + MODULE + '/internal/buildinfo.' + k + '=' + v for k, v in [('Version', PROFILE), ('Commit', commit), ('BuildTime', now)])
        controller = self.work / 'meshstrata-controller'
        self.build(source, './controller/cmd', controller, flags, label='controller-build')
        self.node.mkdir(parents=True)
        for name in ['install.sh', 'meshstrata-installer', 'meshstrata-agent', 'mihomo', 'meshstrata-node.service', 'meshstrata-node.openrc', 'README.md']:
            shutil.copyfile(self.old_node / name, self.node / name)
        shutil.copyfile(controller, self.node / 'meshstrata-controller')
        (self.node / 'source-files.json').write_bytes(source_raw)
        with tarfile.open(self.node / 'source.tar.gz', 'x:gz', compresslevel=3) as archive:
            for name in sorted(inventory):
                archive.add(source / name, arcname=name, recursive=False)
        manifest = json.loads((self.old_node / 'manifest.json').read_text())
        manifest.update(base_commit=base, build_commit=commit, source_digest=digest, build_time=now,
            version=PROFILE, dirty=True, files={n: sha(self.node / n) for n in NODE_FILES if n != 'manifest.json'},
            trust='Fresh isolated local first-install development key; independently approve external key/tool/index fingerprints; never production or upgrade authority. Agent and Installer keep recorded original build identities.')
        write(self.node / 'manifest.json', manifest)
        self.sign(self.node, NODE_FILES)
        for path in self.node.iterdir():
            path.chmod(0o755 if path.name in ['install.sh', 'meshstrata-installer', 'meshstrata-agent', 'meshstrata-controller', 'mihomo'] else 0o644)
        self.recovery.mkdir()
        for path in self.old_rec.iterdir():
            if path.is_file() and path.name not in ['manifest.json', 'SHA256SUMS', 'SHA256SUMS.sig', 'review-key.pub']:
                shutil.copyfile(path, self.recovery / path.name)
        rec = json.loads((self.old_rec / 'manifest.json').read_text())
        rec.update(tested_input_release_sha256=sha(self.node / 'SHA256SUMS'),
            first_install_profile=PROFILE, trust='Fresh isolated local first-install development signature; retained Recovery executable/source/buildinfo, newly bound Node index; no prior-profile acceptance is claimed for this combination.')
        write(self.recovery / 'manifest.json', rec)
        self.sign(self.recovery, ['meshstrata-recovery', 'recovery.md', 'source-files.json', 'source.tar.gz', 'manifest.json'])
        (self.recovery / 'meshstrata-recovery').chmod(0o755)
        (self.media / 'ui').mkdir()
        shutil.copytree(frontend, self.media / 'ui/frontend')
        write(self.media / 'ui/frontend-manifest.json', assets)
        shutil.copyfile(self.work / 'frontend-source.json', self.media / 'ui/frontend-source.json')
        write(self.work / 'roles.json', dict(key=pin, controller=sha(self.node / 'meshstrata-controller'), node_index=sha(self.node / 'SHA256SUMS'), recovery_index=sha(self.recovery / 'SHA256SUMS'), ui_index=assets['index.html'], source_digest=digest, build_commit=commit, source_base_commit=base))
        assert json.loads(run([self.node / 'meshstrata-controller', 'version']))['commit'] == commit
        run([self.node / 'meshstrata-installer', '--bundle', self.node, '--trust-key', self.node / 'review-key.pub', '--trust-key-sha256', pin, '--installer-sha256', INSTALLER, '--verify-only'], stderr=subprocess.PIPE)

    def adapter(self):
        pin = self.trust()
        signed(self.node, pin)
        signed(self.recovery, pin)
        assert not self.service.exists()
        source = self.work / 'service-source'
        source.mkdir(mode=0o700)
        raw = run(['go', 'list', '-mod=readonly', '-deps', '-json', './installer/controller-service'], cwd=ROOT, env=self.env).decode()
        decoder, names = json.JSONDecoder(), {'go.mod', 'go.sum', 'scripts/release/package-schema15-media.py', 'scripts/release/schema15-media/guide.md', 'scripts/release/schema15-media/media.sh.in'}
        while raw.strip():
            raw = raw.lstrip()
            obj, end = decoder.raw_decode(raw)
            raw = raw[end:]
            if obj.get('Module', {}).get('Path') != MODULE:
                continue
            directory = Path(obj['Dir'])
            assert directory.is_relative_to(ROOT)
            files = obj.get('GoFiles', []) + obj.get('EmbedFiles', []) + obj.get('SFiles', [])
            if obj['ImportPath'] == MODULE + '/installer/controller-service':
                files += obj.get('TestGoFiles', [])
            names.update((directory / name).relative_to(ROOT).as_posix() for name in files)
        replacements = {
            '9f76c35df648cd579e126ca5ec32bb39aeeb18c14d0c856258588b5c0e2e2678': pin,
            '7babec439ec1add1fcf2f41645e91f41bfbdb9bb5ce6ea97cfd96d8b10a94e29': sha(self.node / 'SHA256SUMS'),
            '50ca5ce879dd97964b1e47d878d32aad7c84d8c8c0935f0f89577528be11b0aa': sha(self.node / 'meshstrata-controller'),
            'ec73363b491a4d4817489138148d147e4a5ca6ffad6de617d9e5168fca56d4d0': sha(self.node / 'meshstrata-controller'),
            'd3c3ca788f1da85dfbf1c15eca6f136527c78a2ae948f076310464acfb1f0781': pin,
            'a53228cfea91e3b00c4e4f2d57dff5716f6b55f80558567bb3b1d6111d1be6ce': sha(self.node / 'SHA256SUMS'),
            'e5319a49f9d2d7c55471e7ca06ffc4180d4f901f65f6acda9e7e612d2e549f2b': sha(self.node / 'manifest.json'),
            'd166c2f72880353fc962b1f3af63b11ceae0783d99631d1c3725e34054169487': sha(self.recovery / 'SHA256SUMS'),
            'e3eeefac70b1e6ebb73c1441c8da071751d01816f7fedd70f76bd8a21a2dcc21': RECOVERY,
            'b16-egress-controller-v1': PROFILE,
        }
        inventory, delta = {}, {}
        for name in sorted(names):
            path, dest = ROOT / name, source / name
            data = path.read_bytes()
            if name.startswith('installer/controller-service/') and name.endswith('.go'):
                original = data
                for old, new in replacements.items():
                    data = data.replace(old.encode(), new.encode())
                if data != original:
                    delta[name] = dict(original=hashlib.sha256(original).hexdigest(), frozen=hashlib.sha256(data).hexdigest())
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
            inventory[name] = sha(dest)
        assert set(delta) == {'installer/controller-service/main.go', 'installer/controller-service/trust.go', 'installer/controller-service/profile.go'}
        for action in ['test', 'vet', 'build']:
            self.build(source, './installer/controller-service', self.work / 'meshstrata-service' if action == 'build' else None, '-buildid=', action=action, label='service-' + action)
        self.service.mkdir()
        shutil.copyfile(self.work / 'meshstrata-service', self.service / 'meshstrata-service')
        original = ROOT / '.local/b17-release/controller-service-v1'
        for name in ['controller-service.sh', 'meshstrata-controller.service', 'meshstrata-controller.openrc']:
            shutil.copyfile(original / name, self.service / name)
        shutil.copyfile(ROOT / 'scripts/release/schema15-media/guide.md', self.service / '入口说明.md')
        write(self.service / 'source-files.json', inventory)
        with tarfile.open(self.service / 'source.tar.gz', 'x:gz', compresslevel=3) as archive:
            for name in sorted(inventory):
                archive.add(source / name, arcname=name, recursive=False)
        manifest = dict(Contract='meshstrata.controller-egress-service.v1', Profile=PROFILE, Status='local_development_first_install',
            ProductDigest=sha(self.node / 'SHA256SUMS'), ControllerSHA256=sha(self.node / 'meshstrata-controller'),
            ControllerDeltaSumsSHA256=sha(self.node / 'SHA256SUMS'), RecoverySumsSHA256=sha(self.recovery / 'SHA256SUMS'),
            SourceDigest=sha(self.service / 'source-files.json'), SourceDelta=delta, ReleaseSchema=15, UICommit=UI_COMMIT,
            Trust='Fresh isolated local development key; no production trust or in-place upgrade/adoption',
            Role='fresh controller-only / resumable both; Ubuntu systemd / Alpine OpenRC; fixed exact recovery profile',
            RestoredSystemServiceAdoption=False, Roles=dict(controller='roles/node/meshstrata-controller', node='roles/node', recovery='roles/recovery'),
            BuildChecks={a: json.loads((self.work / ('service-' + a + '-check.json')).read_text()) for a in ['test', 'vet', 'build']})
        write(self.service / 'manifest.json', manifest)
        self.sign(self.service, SERVICE_FILES)
        for path in self.service.iterdir():
            path.chmod(0o755 if path.name in ['meshstrata-service', 'controller-service.sh'] else 0o644)

    def finish(self):
        pin = self.trust()
        for folder in [self.node, self.recovery, self.service]:
            signed(folder, pin)
        template = (ROOT / 'scripts/release/schema15-media/media.sh.in').read_text()
        values = dict(KEY=pin, INSTALLER=INSTALLER, SERVICE=sha(self.service / 'meshstrata-service'), CONTROLLER=sha(self.node / 'meshstrata-controller'), AGENT=AGENT, BOOTSTRAP=sha(self.service / 'controller-service.sh'), RECOVERY=RECOVERY)
        for name, value in values.items():
            template = template.replace('@' + name + '@', value)
        assert not re.search(r'@[A-Z]+@', template)
        (self.media / 'media.sh').write_text(template)
        (self.media / 'media.sh').chmod(0o755)
        assembly = self.media / 'source'
        assembly.mkdir()
        for name in ['package-schema15-media.py', 'schema15-media/media.sh.in', 'schema15-media/guide.md']:
            shutil.copyfile(ROOT / 'scripts/release' / name, assembly / Path(name).name)
        shutil.copyfile(ROOT / 'scripts/release/schema15-media/guide.md', self.media / '开始使用.md')
        shutil.copyfile(self.work / 'review-key.pub', self.media / 'review-key.pub')
        roles = {role: dict(path='roles/node/meshstrata-' + role, sha256=sha(self.node / ('meshstrata-' + role))) for role in ['controller', 'agent', 'installer']}
        roles.update(recovery=dict(path='roles/recovery/meshstrata-recovery', sha256=RECOVERY), service=dict(path='roles/service/meshstrata-service', sha256=values['SERVICE']), mihomo=dict(path='roles/node/mihomo', sha256=sha(self.node / 'mihomo')))
        metadata = dict(contract='meshstrata.offline-media.v1', profile=PROFILE, status='local_development_candidate', os='linux', architecture='amd64', production_trust=False, upgrades=False, release_schema=15,
            roles=roles, public_key_file_sha256=pin, node_index_sha256=sha(self.node / 'SHA256SUMS'), recovery_index_sha256=sha(self.recovery / 'SHA256SUMS'), service_index_sha256=sha(self.service / 'SHA256SUMS'),
            ui_commit=UI_COMMIT, frontend_manifest_sha256=sha(self.media / 'ui/frontend-manifest.json'), frontend_index_sha256=sha(self.media / 'ui/frontend/index.html'),
            controller_changed_from_recovery_QA=True, old_recovery_acceptance_applies=False, recovery_note='Unchanged tool implementation; new Node index and actual new Controller require this new matching profile and fresh recovery acceptance.')
        write(self.media / 'MEDIA.json', metadata)
        write(self.media / 'public-role-fingerprints.json', roles)
        # Inner signatures/indices are themselves part of the transport inventory.
        names = [str(p.relative_to(self.media)) for p in sorted(self.media.rglob('*')) if p.is_file() and (p.parent != self.media or p.name not in ['SHA256SUMS', 'SHA256SUMS.sig'])]
        self.sign(self.media, names)
        run(['sh', self.media / 'media.sh', 'verify'], env=self.env, stderr=subprocess.PIPE)
        archive = self.base / (PROFILE + '.tar.gz')
        assert not archive.exists()
        with tarfile.open(archive, 'x:gz', compresslevel=3) as tar:
            tar.add(self.media, arcname=PROFILE, recursive=True)
        matching = dict(self.handoff)
        matching.update(status='ready_for_independent_new_first_install_profile_recovery_QA', composite_controller=False,
            evidence_level='New Controller/UI and signed Node index; old recovery QA result retained only as source/tool baseline. Use this exact new profile for fresh cold-backup/empty-restore.',
            release15=dict(directory=str(self.node), trust_key=str(self.node / 'review-key.pub'), trust_key_sha256=pin, sha256sums_sha256=sha(self.node / 'SHA256SUMS')),
            recovery_package=dict(directory=str(self.recovery), trust_key=str(self.recovery / 'review-key.pub'), trust_key_sha256=pin, sha256sums_sha256=sha(self.recovery / 'SHA256SUMS'), manifest_sha256=sha(self.recovery / 'manifest.json')),
            roles={role: dict(path=str(self.media / value['path']), sha256=value['sha256']) for role, value in roles.items() if role != 'service'},
            trust=dict(scope='new isolated local first-install development profile; external independent approval required; not production', public_key_file_sha256=pin),
            recovery_profile=dict(schema=15, controller_sha256=values['CONTROLLER'], agent_sha256=AGENT, node_signed_index_sha256=sha(self.node / 'SHA256SUMS'), controller_override_required=False))
        matching['commands'] = dict(
            native_node_verify=[str(self.node / 'meshstrata-installer'), '--bundle', str(self.node), '--trust-key', str(self.node / 'review-key.pub'), '--trust-key-sha256', pin, '--installer-sha256', INSTALLER, '--verify-only'],
            tool_version=['sh', str(self.media / 'media.sh'), 'recovery', 'version'],
            matching_backup=['sh', str(self.media / 'media.sh'), 'recovery', 'backup'],
            matching_restore=['sh', str(self.media / 'media.sh'), 'recovery', 'restore'],
            qa_preflight=['python3', '-B', 'scripts/integration/b16restore/run.py', '--preflight', '--handoff', '.local/b16-schema15-recovery-handoff.json'])
        matching['source'] = dict(base_commit=json.loads((self.work / 'roles.json').read_text())['source_base_commit'], dirty=True,
            actual_binary_buildinfo={role: json.loads(run([self.node / ('meshstrata-' + role), 'version'])) for role in ['controller', 'agent']},
            recovery_buildinfo=json.loads(run([self.recovery / 'meshstrata-recovery', 'version'])),
            frontend_commit=UI_COMMIT, frontend_manifest_sha256=metadata['frontend_manifest_sha256'],
            note='New Controller rebuild over the exact previous backend inventory and cd9af68 UI; Agent/Recovery bytes retained; each source snapshot records its own recipe stage.')
        matching['public_role_fingerprints'] = dict(path=str(self.media / 'public-role-fingerprints.json'), sha256=sha(self.media / 'public-role-fingerprints.json'))
        matching['resource'] = dict(delivery_directory=str(self.media), do_not_unmount_before_QA=True, mount_limit_bytes=512 << 20,
            readonly_inputs=[str(self.node), str(self.recovery)], note='New private executable mount; no old candidate overwritten.')
        matching['scope_limits'] = ['New profile requires independent first-install/recovery acceptance; prior QA result applies to prior Controller/index only', 'No upgrade/adoption', 'No production trust', 'No host services touched by producer']
        matching['profile'] = dict(path=str(self.media / 'MEDIA.json'), sha256=sha(self.media / 'MEDIA.json'), sha256sums_sha256=sha(self.media / 'SHA256SUMS'), trust_key=str(self.media / 'review-key.pub'), trust_key_sha256=pin)
        write(ROOT / '.local/b16-schema15-recovery-handoff.json', matching)
        ready = dict(status='candidate_frozen_producer_checks_pending_independent_install_and_recovery', profile=PROFILE,
            directory=str(self.media), archive=str(archive), archive_bytes=archive.stat().st_size, archive_sha256=sha(archive),
            media_json_sha256=sha(self.media / 'MEDIA.json'), signed_index_sha256=sha(self.media / 'SHA256SUMS'), entry_sha256=sha(self.media / 'media.sh'), public_key_file_sha256=pin,
            roles=matching['roles'], service=dict(directory=str(self.service), sha256=values['SERVICE'], index_sha256=sha(self.service / 'SHA256SUMS'), bootstrap_sha256=values['BOOTSTRAP']),
            node_index_sha256=metadata['node_index_sha256'], recovery_index_sha256=metadata['recovery_index_sha256'], ui=metadata,
            matching_recovery_handoff=str(ROOT / '.local/b16-schema15-recovery-handoff.json'),
            source= json.loads((self.work / 'roles.json').read_text()), producer_logs=str(self.work),
            commands=dict(verify=['sh', str(self.media / 'media.sh'), 'verify'], node_verify=['sh', str(self.media / 'media.sh'), 'node', '--verify-only'], recovery_version=['sh', str(self.media / 'media.sh'), 'recovery', 'version']),
            scope='New clean first-install both/controller-only/standalone Node development candidate, no upgrade/adoption. No host production services touched.',
            not_claimed=['Independent Ubuntu/systemd and Alpine/OpenRC fresh installation','New actual Controller/profile cold backup/empty-target restore until recorded separately','Public T04 or production trust'],
            resource=dict(mount=str(self.base), limit_bytes=512 << 20, keep_mounted=True, private_signing_material_outside_media=True), git_action='No push/staging/commit')
        write(ROOT / '.local/b16-schema15-media-ready.json', ready)
        print(json.dumps({k: ready[k] for k in ['status', 'directory', 'archive', 'archive_sha256', 'entry_sha256', 'public_key_file_sha256']}, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--work', type=Path, required=True)
    parser.add_argument('--stage', choices=['roles', 'service', 'finish'], required=True)
    args = parser.parse_args()
    release = Release(args.work.resolve())
    dict(roles=release.roles, service=release.adapter, finish=release.finish)[args.stage]()


if __name__ == '__main__':
    main()
