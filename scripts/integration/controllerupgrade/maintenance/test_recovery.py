from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import stat
from subprocess import CompletedProcess
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import call, patch

import recovery


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name)

    def test_cold_input_is_independent_and_source_lock_exclusive(self):
        state, copy = self.path/'state', self.path/'copy'
        state.mkdir(mode=0o700)
        (state/'process.lock').touch(mode=0o600)
        (state/'controller.db').write_bytes(b'original')
        (state/'controller.db-wal').write_bytes(b'committed')
        with recovery.locked_source(state):
            with self.assertRaises(BlockingIOError), recovery.locked_source(state):
                self.fail('source lock admitted a second writer')
            recovery.stage_state(state, copy)
            self.assertEqual((copy/'controller.db-wal').read_bytes(), b'committed')
            (copy/'controller.db-wal').write_bytes(b'changed')
            (copy/'controller.db-shm').touch()
            self.assertFalse((state/'controller.db-shm').exists())
            self.assertEqual((state/'controller.db-wal').read_bytes(), b'committed')
        with recovery.locked_source(state):
            with self.assertRaisesRegex(recovery.ColdRecoveryError, 'target exists'):
                recovery.stage_state(state, copy)

    def test_staging_rejects_linked_inputs(self):
        state, copy = self.path/'state', self.path/'copy'
        state.mkdir(mode=0o700)
        (state/'db').touch()
        for link in (os.symlink, os.link):
            link(state/'db', state/'other')
            with self.assertRaisesRegex(recovery.ColdRecoveryError, 'unexpected cold state'):
                recovery.stage_state(state, copy)
            self.assertFalse(copy.exists())
            (state/'other').unlink()

    def test_wrong_key_requires_specific_refusal(self):
        def run(*args, **kwargs):
            self.assertEqual(args[:4], ('sh', '/media/source/media.sh', 'svc', 'restore'))
            self.assertEqual(kwargs, {'check': False, 'timeout': 120})
            return CompletedProcess(args, 1, b'', b'BACKUP_TARGET_EXISTS_OR_UNSAFE\nexit status 1\n')

        with self.assertRaisesRegex(recovery.ColdRecoveryError, 'BACKUP_TARGET_EXISTS_OR_UNSAFE'):
            recovery.run_recovery(SimpleNamespace(run=run), self.path, 'restore', 'restore',
                                  expected_error=recovery.WRONG_KEY)
        self.assertEqual(stat.S_IMODE((self.path / 'restore.stderr').stat().st_mode), 0o600)

    def test_public_wrapper_receipt_checks_exact_controller_binding(self):
        binding = dict(profile=recovery.PROFILE, controller_delta_verified=True, recovery_verified=True,
                       controller_sha256=recovery.CONTROLLER_SHA256)
        receipt = dict(action='keygen', status='created')

        def run(*args, **kwargs):
            stdout = '\n'.join(json.dumps(row) for row in (binding, receipt)).encode()
            return CompletedProcess(args, 0, stdout, b'')

        guest = SimpleNamespace(run=run)
        self.assertEqual(recovery.run_recovery(guest, self.path, 'keygen', 'recovery-keygen'), receipt)
        binding['controller_sha256'] = '0' * 64
        with self.assertRaisesRegex(recovery.ColdRecoveryError, 'unexpected signed Controller binding'):
            recovery.run_recovery(guest, self.path, 'bad-binding', 'recovery-keygen')

    def test_observation_reads_committed_wal_without_touching_source(self):
        source = self.path / 'source'
        source.mkdir()
        dbfile = source / 'controller.db'
        observation = self.path / 'private-copy'
        with closing(sqlite3.connect(dbfile)) as db:
            self.assertEqual(db.execute('PRAGMA journal_mode=WAL').fetchone(), ('wal',))
            db.executescript('''
                CREATE TABLE schema_migrations(version);
                CREATE TABLE app_metadata(key, value);
                INSERT INTO app_metadata VALUES('instance_id', 'unit-test');
                CREATE TABLE settings(id);
                INSERT INTO settings VALUES(1);
                CREATE TABLE b02_management_ca(singleton);
                INSERT INTO b02_management_ca VALUES(1);
                CREATE TABLE credentials(id);
                CREATE TABLE b01_auth_state(id, initialized);
                INSERT INTO b01_auth_state VALUES(1, 1);
                CREATE TABLE b01_administrator(id, revision);
                INSERT INTO b01_administrator VALUES(1, 1);
                CREATE TABLE b01_sessions(admin_id, admin_revision, expires_at);
            ''')
            db.executemany('INSERT INTO schema_migrations VALUES(?)', [(i,) for i in range(1, 13)])
            db.execute('PRAGMA wal_autocheckpoint=0')
            db.execute('INSERT INTO b01_sessions VALUES(1, 1, ?)', (int(time.time()) + 120,))
            db.commit()
            before = {path.name: (path.stat().st_mtime_ns, path.read_bytes()) for path in source.iterdir()}
            _, sessions, current = recovery.observe_database(dbfile, private_copy=observation)
            after = {path.name: (path.stat().st_mtime_ns, path.read_bytes()) for path in source.iterdir()}
            self.assertEqual((sessions, current), (1, 1))
            self.assertEqual(before, after)
        self.assertFalse(observation.exists())

    @unittest.skipUnless(os.geteuid() == 0, 'restore permissions require the original root administrator')
    def test_restore_access_removes_group_traversal_on_failure(self):
        secure = self.path / 'secure'
        secure.mkdir(mode=0o700)
        cold = secure / 'cold'
        cold.mkdir(mode=0o700)
        with patch.object(recovery.os, 'chown') as chown:
            with self.assertRaisesRegex(RuntimeError, 'trial failure'):
                with recovery.restore_access(secure, cold, 65534):
                    for path in (secure, cold):
                        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o710)
                    raise RuntimeError('trial failure')
        self.assertEqual(chown.call_args_list, [call(cold, 0, 65534), call(secure, 0, 65534),
                         call(secure, 0, os.getegid()), call(cold, 0, os.getegid())])
        for path in (secure, cold):
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o700)


if __name__ == '__main__':
    unittest.main()
