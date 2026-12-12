#!/usr/bin/env python3
"""Fixed real media + disposable installed-layout regressions; never manage services."""
import argparse
import copy
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('controller_preflight', HERE / 'main.py')
app = importlib.util.module_from_spec(spec)
spec.loader.exec_module(app)


def encoded(value):
    return (json.dumps(value, sort_keys=True, indent=2) + '\n').encode()


def write(path, data, mode=0o644, uid=0, gid=0):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    path.chmod(mode)
    os.chown(path, uid, gid)


def fingerprint(root):
    result = {}
    for p in sorted(root.rglob('*')):
        s = p.lstat()
        result[str(p.relative_to(root))] = [s.st_mode, s.st_uid, s.st_gid, s.st_mtime_ns,
            os.readlink(p) if p.is_symlink() else hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else None]
    return result


def fixture(root, init, source, cert, private):
    uid, gid = 27001, 27001
    root.mkdir(mode=0o700)
    for path in ['etc', 'usr/lib', 'var/lib', 'opt', 'tmp']:
        (root / path).mkdir(parents=True, exist_ok=True)
    (root / 'tmp').chmod(0o1777)
    if init == 'systemd':
        write(root / 'usr/lib/os-release', b'ID=ubuntu\nVERSION_ID="24.04"\n')
        (root / 'etc/os-release').symlink_to('../usr/lib/os-release')
    else:
        write(root / 'etc/os-release', b'ID=alpine\nVERSION_ID=3.22.2\n')
    write(root / 'etc/passwd', ('root:x:0:0:root:/root:/bin/sh\n' +
        f'{app.NAME}:x:{uid}:{gid}::/var/lib/{app.NAME}:/sbin/nologin\n').encode())
    members = app.NAME if init == 'openrc' else ''
    write(root / 'etc/group', f'root:x:0:\n{app.NAME}:x:{gid}:{members}\n'.encode())
    policy = dict(Origin='https://panel.test:18443', Listen='127.0.0.1:18443',
        ControlOrigin='https://control.test:18444', ControlListen='127.0.0.1:18444',
        Names=['control.test','panel.test'], Canary=['127.0.0.1:19001'])
    intent = dict(Contract='meshstrata.controller-install.v1', Product=source['spec']['roles']['node']['index_sha256'],
        Addon=source['spec']['roles']['service']['index_sha256'], Init=init, Policy=policy)
    mark = encoded(intent)
    for logical, mode, owner, group in [(app.ETC,0o755,0,0), (app.BIN,0o755,0,0),
            (app.STATE,0o700,uid,gid), (app.ETC+'/keys',0o700,uid,gid)]:
        directory = root / logical.lstrip('/')
        directory.mkdir(parents=True, exist_ok=True)
        directory.chmod(mode)
        os.chown(directory, owner, group)
        write(directory / app.MARKER, mark, 0o600, owner, group)
    binary = root / app.EXE.lstrip('/')
    shutil.copyfile(source['roles']['controller'] / 'meshstrata-controller', binary)
    binary.chmod(0o755)
    materials = {'web-cert.pem':cert, 'web-ca.pem':cert, 'web-key.pem':private,
                 'master.key':os.urandom(32), 'bootstrap.json':b'{"fixture":"not an administrator credential"}\n',
                 'bootstrap-proof':b'isolated ownership fixture only\n'}
    hashes = {}
    for name, data in materials.items():
        logical = app.ETC + '/keys/' + name
        write(root / logical.lstrip('/'), data, 0o600, uid, gid)
        hashes[logical] = hashlib.sha256(data).hexdigest()
    cfg = dict(state_dir=app.STATE, listen_address=policy['Listen'], log_level='warn', log_file_bytes=5<<20,
        log_files=4, log_total_bytes=20<<20, log_retention_seconds=604800,
        secure=dict(enable_v2=True, public_origin=policy['Origin'], egress_probes=policy['Canary'],
            tls_cert_file=app.ETC+'/keys/web-cert.pem', tls_key_file=app.ETC+'/keys/web-key.pem',
            web_ca_file=app.ETC+'/keys/web-ca.pem', allowed_origins=[policy['Origin']], current_key_id='service-v1',
            key_files={'service-v1':app.ETC+'/keys/master.key'}, bootstrap_file=app.ETC+'/keys/bootstrap.json',
            control_listen_address=policy['ControlListen'], controller_url=policy['ControlOrigin'], server_names=policy['Names']))
    cfg_raw = encoded(cfg)
    write(root / app.CONFIG.lstrip('/'), cfg_raw)
    progress = dict(Contract='meshstrata.controller-install-state.v1', UID=uid, GID=gid,
        ConfigHash=hashlib.sha256(cfg_raw).hexdigest(), Initialized=True, Materials=hashes)
    write(root / (app.ETC+'/install-state.json').lstrip('/'), encoded(progress), 0o600)
    unit = '/etc/systemd/system/'+app.NAME+'.service' if init == 'systemd' else '/etc/init.d/'+app.NAME
    leaf = 'meshstrata-controller.service' if init == 'systemd' else 'meshstrata-controller.openrc'
    write(root / unit.lstrip('/'), (source['roles']['service']/leaf).read_bytes(), 0o644 if init == 'systemd' else 0o755)
    # Real signed001-012 SQL, executed only in this newly generated local fixture.
    db_path = root / (app.STATE+'/controller.db').lstrip('/')
    db = sqlite3.connect(db_path)
    db.execute('CREATE TABLE schema_migrations(version INTEGER PRIMARY KEY)')
    with tarfile.open(source['roles']['node'] / 'source.tar.gz') as archive:
        for name in sorted(source['migrations']):
            sql = archive.extractfile('controller/internal/storage/migrations/'+name).read().decode()
            db.executescript(sql)
            db.execute('INSERT INTO schema_migrations VALUES (?)', (int(name[:3]),))
            db.commit()
    db.close()
    db_path.chmod(0o600)
    os.chown(db_path, uid, gid)
    return app.Installation(root), progress


class PreflightTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if os.geteuid() != 0:
            raise unittest.SkipTest('isolated root-owned layout regression requires root; creates no system accounts')
        cls.temp = tempfile.TemporaryDirectory(prefix='controller-preflight-', dir=ARGS.scratch)
        cls.work = Path(cls.temp.name)
        cls.pins = app.decode(app.file_read(HERE/'profiles.json'))
        cls.source = app.verify_medium(ARGS.source_media, cls.pins['source'])
        cls.target = app.verify_medium(ARGS.target_media, cls.pins['target'])
        cls.input_hashes = {str(p): app.sha(p) for p in [ARGS.source_media/'SHA256SUMS', ARGS.target_media/'SHA256SUMS',
            cls.source['roles']['controller']/'meshstrata-controller', cls.target['roles']['controller']/'meshstrata-controller']}
        cert, key = cls.work/'cert.pem', cls.work/'key.pem'
        subprocess.run(['openssl','req','-x509','-newkey','ed25519','-nodes','-days','2','-keyout',str(key),
            '-out',str(cert),'-subj','/CN=panel.test','-addext','subjectAltName=DNS:panel.test'], check=True, capture_output=True)
        cls.layouts = {}
        for init in ['systemd','openrc']:
            cls.layouts[init] = fixture(cls.work/init, init, cls.source, cert.read_bytes(), key.read_bytes())

    @classmethod
    def tearDownClass(cls):
        for path, digest in cls.input_hashes.items():
            assert app.sha(path) == digest, 'frozen medium changed'
        cls.temp.cleanup()

    def setUp(self):
        self.installation, self.progress = self.layouts['systemd']

    def expected_refusal(self, code, fn):
        with self.assertRaises(app.Refused) as caught:
            fn()
        self.assertEqual(caught.exception.code, code)

    def args(self, root):
        return argparse.Namespace(source_media=ARGS.source_media, target_media=ARGS.target_media,
            root=root, packages_only=False, work_dir='/var/lib/meshstrata-controller-upgrade', backup_parent='/var/lib', scratch_dir='/tmp')

    def test_real_media_and_composite_sources(self):
        self.assertEqual(len(self.source['migrations']),12)
        self.assertEqual(len(self.target['migrations']),15)
        self.assertTrue(all(self.target['migrations'][n] == h for n,h in self.source['migrations'].items()))
        self.assertFalse(self.target['service']['RestoredSystemServiceAdoption'])

    def test_ubuntu_and_alpine_actual_cli_read_only(self):
        # Each CLI re-verifies the real fixed media and reads a separate disposable
        # original-version installed layout. No service/init/runtime is created.
        for init,(installation, _) in self.layouts.items():
            before = fingerprint(installation.root)
            command = [sys.executable,'-B',str(HERE/'main.py'),'--source-media',str(ARGS.source_media),
                '--target-media',str(ARGS.target_media),'--root',str(installation.root)]
            run = subprocess.run(command,capture_output=True,timeout=180)
            self.assertEqual(run.returncode,3,run.stderr.decode())
            result = json.loads(run.stdout)
            self.assertEqual(result['installation']['init'],init)
            self.assertEqual(result['database']['schema'],12)
            self.assertFalse(result['upgrade_allowed'])
            codes = {b['code'] for b in result['blockers']}
            self.assertIn('CU_SCHEMA_ROLLBACK_UNSUPPORTED',codes)
            self.assertIn('CU_UPGRADE_TRANSACTION_MISSING',codes)
            self.assertIn('CU_LIVE_RUNTIME_NOT_OBSERVED',codes)
            self.assertEqual(before,fingerprint(installation.root))
            self.assertFalse(installation.path('/var/lib/meshstrata-controller-upgrade').exists())
            if ARGS.evidence:
                (ARGS.evidence/(init+'-readonly.json')).write_bytes(run.stdout)

    def test_missing_or_foreign_intent_and_pending_config(self):
        p = self.installation.path(app.ETC+'/install-state.json')
        original = p.read_bytes()
        for field,value,code in [('PendingConfig','YQ==','CU_PENDING_CONFIGURATION'),('NodeInstalled',True,'CU_BOTH_ROLE_UNSUPPORTED')]:
            try:
                changed = dict(self.progress);changed[field] = value;p.write_bytes(encoded(changed))
                self.expected_refusal(code,lambda:self.installation.inspect(self.source))
            finally:p.write_bytes(original)
        mark = self.installation.path(app.ETC+'/'+app.MARKER)
        original = mark.read_bytes()
        mark.unlink()
        try:self.expected_refusal('CU_SOURCE_NOT_MANAGED',lambda:self.installation.inspect(self.source))
        finally:write(mark,original,0o600)
        try:
            foreign = json.loads(original);foreign['Addon'] = '0'*64;mark.write_bytes(encoded(foreign))
            self.expected_refusal('CU_FOREIGN_INSTALL_INTENT',lambda:self.installation.inspect(self.source))
        finally:mark.write_bytes(original)

    def test_alpine_self_primary_member_and_extra_members(self):
        installation,_ = self.layouts['openrc']
        self.assertEqual(installation.inspect(self.source)['init'],'openrc')
        group = installation.path('/etc/group');original = group.read_bytes()
        try:
            group.write_bytes(original.replace((app.NAME+'\n').encode(),(app.NAME+',intruder\n').encode()))
            self.expected_refusal('CU_GROUP_MISMATCH',lambda:installation.inspect(self.source))
            group.write_bytes(original+b'extra:x:27002:meshstrata-controller\n')
            self.expected_refusal('CU_EXTRA_GROUP_OR_MEMBER',lambda:installation.inspect(self.source))
        finally:group.write_bytes(original)

    def test_unknown_node_service_and_key_changes_are_refused(self):
        node = self.installation.path('/etc/meshstrata-node');node.mkdir()
        try:self.expected_refusal('CU_LOCAL_NODE_UNSUPPORTED',lambda:self.installation.inspect(self.source))
        finally:node.rmdir()
        key = self.installation.path(app.ETC+'/keys/master.key');original = key.read_bytes()
        try:
            key.write_bytes(b'0'*32)
            self.expected_refusal('CU_MATERIAL_HASH_MISMATCH',lambda:self.installation.inspect(self.source))
        finally:key.write_bytes(original)
        dropin = self.installation.path('/etc/systemd/system/meshstrata-controller.service.d');dropin.mkdir()
        try:self.expected_refusal('CU_SERVICE_OVERRIDE',lambda:self.installation.inspect(self.source))
        finally:dropin.rmdir()

    def test_config_symlink_fifo_and_writable_material_refused(self):
        cfg = self.installation.path(app.CONFIG);raw = cfg.read_bytes();cfg.unlink()
        try:
            cfg.symlink_to('keys/master.key')
            self.expected_refusal('CU_UNSAFE_FILE_TYPE',lambda:self.installation.inspect(self.source))
            cfg.unlink();os.mkfifo(cfg,0o644)
            self.expected_refusal('CU_UNSAFE_FILE_TYPE',lambda:self.installation.inspect(self.source))
        finally:
            cfg.unlink();write(cfg,raw)
        key = self.installation.path(app.ETC+'/keys/master.key');key.chmod(0o644)
        try:self.expected_refusal('CU_WRONG_MODE',lambda:self.installation.inspect(self.source))
        finally:key.chmod(0o600)

    def test_renewed_web_tls_with_intermediate_and_prior_materials(self):
        with tempfile.TemporaryDirectory(dir=self.work) as tmp:
            work = Path(tmp)
            for name, issuer, extensions in [
                    ('intermediate', 'cert', 'basicConstraints=critical,CA:TRUE'),
                    ('panel.test', 'intermediate', 'subjectAltName=DNS:panel.test\nbasicConstraints=CA:FALSE')]:
                issuer_dir = self.work if issuer == 'cert' else work
                issuer_key = 'key.pem' if issuer == 'cert' else issuer + '.key'
                subprocess.run(['openssl', 'req', '-new', '-newkey', 'ed25519', '-nodes',
                                '-subj', '/CN=' + name, '-keyout', name + '.key', '-out', name + '.csr'],
                               cwd=work, check=True, capture_output=True)
                subprocess.run(['openssl', 'x509', '-req', '-in', name + '.csr', '-days', '1',
                                '-CA', issuer_dir / (issuer + '.pem'), '-CAkey', issuer_dir / issuer_key,
                                '-set_serial', '2', '-extfile', '/dev/stdin', '-out', name + '.pem'],
                               input=extensions.encode(), cwd=work, check=True, capture_output=True)
            ca = (self.work / 'cert.pem').read_bytes()
            install, state = fixture(work / 'root', 'systemd', self.source, ca, (self.work / 'key.pem').read_bytes())
            logical = app.ETC + '/web-0123456789abcdef'
            directory = install.path(logical)
            directory.mkdir(mode=0o700)
            uid, gid = state['UID'], state['GID']
            os.chown(directory, uid, gid)
            marker = directory / app.MARKER
            write(marker, install.read(app.ETC + '/' + app.MARKER), 0o600, uid, gid)
            cfg = app.decode(install.read(app.CONFIG))
            bundle = (work / 'panel.test.pem').read_bytes() + (work / 'intermediate.pem').read_bytes()
            data = {'web-ca.pem': ca, 'web-key.pem': (work / 'panel.test.key').read_bytes(), 'web-cert.pem': bundle}
            for field, leaf in app.WEB_FILES.items():
                path = logical + '/' + leaf
                cfg['secure'][field] = path
                write(directory / leaf, data[leaf], 0o600, uid, gid)
                state['Materials'][path] = hashlib.sha256(data[leaf]).hexdigest()
            write(install.path(app.CONFIG), encoded(cfg))
            state['ConfigHash'] = app.sha(install.path(app.CONFIG))
            write(install.path(app.ETC + '/install-state.json'), encoded(state), 0o600)
            before = fingerprint(install.root)
            self.assertEqual(install.inspect(self.source)['material_files'], 9)
            self.assertEqual(fingerprint(install.root), before)
            old = install.path(app.ETC + '/keys/web-cert.pem')
            old.write_bytes(b'changed')
            self.expected_refusal('CU_MATERIAL_HASH_MISMATCH', lambda: install.inspect(self.source))
            old.write_bytes(ca)
            marker.write_bytes(b'foreign')
            self.expected_refusal('CU_DIRECTORY_INTENT_MISMATCH', lambda: install.inspect(self.source))

    def test_openrc_status_uses_only_native_records(self):
        installation, _ = self.layouts['openrc']
        started = installation.path('/run/openrc/started/' + app.NAME)
        stopping = installation.path('/run/openrc/stopping/' + app.NAME)
        override = installation.path('/etc/conf.d/' + app.NAME + '.default')
        for path in (started, stopping, override):
            path.parent.mkdir(parents=True, exist_ok=True)
        try:
            started.symlink_to('/etc/init.d/' + app.NAME)
            with patch.object(app, 'invoke', side_effect=AssertionError('executed service hook')):
                installation.openrc_started()
                stopping.symlink_to('/etc/init.d/' + app.NAME)
                self.expected_refusal('CU_SOURCE_SERVICE_NOT_RUNNING', installation.openrc_started)
                started.unlink()
                started.symlink_to('/etc/init.d/other')
                self.expected_refusal('CU_OPENRC_STATE_MISMATCH', installation.openrc_started)
            override.write_text('status_pre() { exit 1; }\n')
            self.expected_refusal('CU_SERVICE_OVERRIDE', lambda: installation.inspect(self.source))
        finally:
            for path in (started, stopping, override):
                path.unlink(missing_ok=True)

    def test_wal_is_not_ignored_or_touched(self):
        installation,_ = self.layouts['openrc'];installed = installation.inspect(self.source)
        path = installation.path(app.STATE+'/controller.db')
        db = sqlite3.connect(path)
        try:
            db.execute('PRAGMA journal_mode=WAL')
            db.execute('INSERT INTO schema_migrations VALUES (13)');db.commit()
            for suffix in ['-wal','-shm']:
                p = Path(str(path)+suffix);p.chmod(0o600);os.chown(p,installed['uid'],installed['gid'])
            before = fingerprint(path.parent)
            result = installation.database(installed)
            self.assertIsNone(result['schema'])
            self.assertGreater(result['wal_bytes'],0)
            self.assertEqual(before,fingerprint(path.parent))
        finally:
            db.execute('DELETE FROM schema_migrations WHERE version=13');db.commit()
            db.execute('PRAGMA wal_checkpoint(TRUNCATE)');db.close()

    def test_schema15_source_and_disk_shortage_refused(self):
        installed = self.installation.inspect(self.source)
        path = self.installation.path(app.STATE+'/controller.db')
        original = path.read_bytes()
        db = sqlite3.connect(path)
        try:
            with tarfile.open(self.target['roles']['node']/'source.tar.gz') as archive:
                for name in sorted(self.target['migrations']):
                    if int(name[:3]) <= 12:continue
                    db.executescript(archive.extractfile('controller/internal/storage/migrations/'+name).read().decode())
                    db.execute('INSERT INTO schema_migrations VALUES (?)',(int(name[:3]),));db.commit()
            self.expected_refusal('CU_SOURCE_DATABASE_SCHEMA_UNSUPPORTED',lambda:self.installation.database(installed))
        finally:
            db.close();path.write_bytes(original)
        info = self.installation.database(installed)
        values = argparse.Namespace(f_bavail=1,f_frsize=1)
        with patch.object(app.os,'statvfs',return_value=values):
            result = app.disk_budget(self.installation,installed,info,self.source,self.target,'/var/lib/new-work','/var/lib','/tmp')
        self.assertFalse(result['enough'])
        self.assertEqual(len(result['devices']),1)
        self.assertEqual(result['devices'][0]['required_bytes'],sum(d['bytes'] for d in result['devices'][0]['demands']))

    def test_legacy_tmp_budget_survives_custom_scratch(self):
        installed = self.installation.inspect(self.source)
        info = self.installation.database(installed)
        with patch.object(app.os, 'statvfs', wraps=os.statvfs) as space:
            result = app.disk_budget(self.installation, installed, info, self.source, self.target,
                                     '/var/lib/new-work', '/var/lib', '/var/lib')
        space.assert_any_call(self.installation.path('/tmp'))
        demands = {d['purpose']: d['bytes'] for device in result['devices'] for d in device['demands']}
        self.assertGreater(demands['original_profile_tools_and_snapshot'],
                           self.installation.path(app.EXE).stat().st_size)

    def test_source_archive_traversal_duplicate_and_hash_refused(self):
        for name,members,inventory,code in [
                ('traversal',[('../escape',b'x')],{'../escape':hashlib.sha256(b'x').hexdigest()},'CU_UNSAFE_SOURCE_ARCHIVE'),
                ('duplicate',[('a',b'x'),('a',b'x')],{'a':hashlib.sha256(b'x').hexdigest()},'CU_UNSAFE_SOURCE_ARCHIVE'),
                ('hash',[('a',b'x')],{'a':'0'*64},'CU_SOURCE_MEMBER_MISMATCH')]:
            p = self.work/(name+'.tar.gz')
            with tarfile.open(p,'w:gz') as archive:
                for member,data in members:
                    entry = tarfile.TarInfo(member);entry.size=len(data);archive.addfile(entry,io.BytesIO(data))
            self.expected_refusal(code,lambda:app.verify_source_archive(p,inventory))
            p.unlink()

    def test_composite_inventory_must_resolve_to_signed_base_delta_and_ui(self):
        source = self.source['roles']['controller']
        folder = self.work/'unresolved-composite';folder.mkdir()
        names = ['source-files.json','manifest.json','frontend-source-files.json','frontend-manifest.json','source.tar.gz','frontend.tar.gz']
        try:
            for name in names:shutil.copyfile(source/name,folder/name)
            inv = json.loads((folder/'source-files.json').read_text())
            migration = next(n for n in inv if n.startswith('controller/internal/storage/migrations/'))
            inv[migration] = '0'*64
            (folder/'source-files.json').write_bytes(encoded(inv))
            manifest = json.loads((folder/'manifest.json').read_text())
            manifest['source_inventory_sha256'] = app.sha(folder/'source-files.json')
            (folder/'manifest.json').write_bytes(encoded(manifest))
            base = json.loads((self.source['roles']['node']/'source-files.json').read_text())
            self.expected_refusal('CU_COMPOSITE_SOURCE_UNRESOLVED',lambda:app.source_schema(folder,12,base))
        finally:shutil.rmtree(folder)

    def test_real_key_pin_and_signature_refused(self):
        root = self.work/'bad-signed';root.mkdir()
        original = self.source['roles']['service']
        for name in ['review-key.pub','SHA256SUMS']:
            shutil.copyfile(original/name,root/name)
        write(root/'SHA256SUMS.sig',b'0'*64)
        try:
            self.expected_refusal('CU_SIGNATURE_INVALID',lambda:app.signed(root,self.pins['source']['roles']['service']))
            wrong = dict(self.pins['source']['roles']['service'],key_sha256='0'*64)
            self.expected_refusal('CU_TRUST_KEY_MISMATCH',lambda:app.signed(root,wrong))
        finally:shutil.rmtree(root)


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source-media',type=Path,required=True)
    p.add_argument('--target-media',type=Path,required=True)
    p.add_argument('--scratch',type=Path,required=True)
    p.add_argument('--evidence',type=Path)
    ARGS,remaining = p.parse_known_args()
    ARGS.source_media=ARGS.source_media.absolute();ARGS.target_media=ARGS.target_media.absolute()
    if ARGS.evidence:
        ARGS.evidence.mkdir(mode=0o700)
    unittest.main(argv=[sys.argv[0],*remaining])
