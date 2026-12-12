#!/usr/bin/env python3
"""Exercise the offline rehearsal with the actual fixed signed media."""
import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
import main as rehearsal


class RehearsalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pins = rehearsal.preflight.decode(rehearsal.preflight.file_read(rehearsal.PREFLIGHT / 'profiles.json'))
        release = rehearsal.preflight.verify_medium(cls.source_media, pins['source'])
        cls.old_scripts = rehearsal.archive_migrations(release, sorted(release['migrations']))

    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='controller-rehearsal-suite-', dir='/tmp')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        restored = self.root / 'restored'
        restored.mkdir(mode=0o700)
        self.scratch = self.root / 'scratch'
        self.scratch.mkdir(mode=0o700)
        self.source_db = restored / 'controller.db'
        self.output_db = self.scratch / 'candidate.db'
        self.source_db.touch(mode=0o600)
        with closing(rehearsal.open_db(self.source_db, writable=True)) as db:
            db.execute('CREATE TABLE schema_migrations (version INTEGER PRIMARY KEY, '
                       'applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)')
            for version, body in enumerate(self.old_scripts, 1):
                db.executescript(body)
                db.execute('INSERT INTO schema_migrations (version) VALUES (?)', (version,))
            db.executescript("""
                PRAGMA foreign_keys=ON;
                INSERT INTO b01_administrator VALUES (1,'private-fixture-admin','omitted',1,1,1);
                UPDATE b01_auth_state SET initialized=1 WHERE id=1;
                INSERT INTO app_metadata VALUES ('instance_id','private-fixture-instance');
                INSERT INTO nodes (id, name, connection_mode, role, control_address, country, city, manual_location, updated_at)
                VALUES ('fixture-node','fixture-node','direct','node','127.0.0.1','AB','Fixture City',1,'now');
                INSERT INTO credentials (id, purpose, key_id, ciphertext, created_at)
                VALUES ('fixture-location','location_api','fixture-key',x'1122','now');
                UPDATE settings SET revision=7, log_level='info', log_files=3, location_credential_ref='fixture-location'
                WHERE id=1;
            """)
        self.before = self.source_db.read_bytes()

    def arguments(self, **replace):
        args = dict(restored_db=self.source_db, scratch_dir=self.scratch, output_db=self.output_db,
                    source_media=self.source_media, target_media=self.target_media, ack_offline_restored_copy=True)
        args.update(replace)
        return argparse.Namespace(**args)

    def cli(self, **replace):
        command = [sys.executable, '-B', str(Path(rehearsal.__file__))]
        for arg, val in vars(self.arguments(**replace)).items():
            if isinstance(val, bool):
                if val:
                    command.append('--' + arg.replace('_', '-'))
            elif val is not None:
                command.extend(('--' + arg.replace('_', '-'), str(val)))
        run = subprocess.run(command, capture_output=True, text=True, timeout=60)
        self.assertEqual(run.stderr, '')
        self.assertNotIn(str(self.root), run.stdout)
        self.assertNotIn('private-fixture-', run.stdout)
        return run.returncode, json.loads(run.stdout)

    def assert_blocked(self, code, **replace):
        exit_code, result = self.cli(**replace)
        self.assertEqual(exit_code, 3, result)
        self.assertEqual(result['error_code'], code)
        self.assertFalse(result['upgrade_allowed'])
        self.assertFalse(result['copy_retained'])
        self.assertEqual(self.source_db.read_bytes(), self.before)

    def test_signed_migration_preserves_populated_fixture(self):
        exit_code, result = self.cli()
        self.assertEqual(exit_code, 0, result)
        self.assertEqual(result['status'], 'passed')
        self.assertEqual((result['source_schema'], result['copy_schema']), (12, 15))
        self.assertTrue(result['copy_retained'])
        self.assertFalse(result['upgrade_allowed'])
        self.assertEqual(self.source_db.read_bytes(), self.before)
        self.assertEqual(list(self.scratch.iterdir()), [self.output_db])
        self.assertEqual(self.output_db.stat().st_mode & 0o777, 0o600)
        self.assertNotEqual(self.output_db.stat().st_ino, self.source_db.stat().st_ino)
        with closing(rehearsal.open_db(self.output_db)) as db:
            self.assertEqual(rehearsal.versions(db, 15), tuple(range(1, 16)))
            self.assertEqual(db.execute('SELECT revision, log_level, log_files FROM settings').fetchone(), (7, 'info', 3))
            self.assertEqual(db.execute('SELECT city, manual_location FROM nodes').fetchone(), ('Fixture City', 1))
            self.assertEqual(db.execute('SELECT ciphertext FROM credentials').fetchone(), (b'\x11\x22',))
        candidate = self.output_db.read_bytes()
        self.assert_blocked('CR_OUTPUT_ALREADY_EXISTS')
        self.assertEqual(self.output_db.read_bytes(), candidate)

    def test_success_with_no_retained_copy(self):
        exit_code, result = self.cli(output_db=None)
        self.assertEqual(exit_code, 0, result)
        self.assertFalse(result['copy_retained'])
        self.assertFalse(list(self.scratch.iterdir()))
        self.assertEqual(self.source_db.read_bytes(), self.before)

    def test_source_path_and_sidecar_refusals(self):
        self.assert_blocked('CR_OFFLINE_RESTORED_COPY_ACK_REQUIRED', ack_offline_restored_copy=False)
        self.assert_blocked('CR_OUTPUT_EQUALS_SOURCE', output_db=self.source_db)
        self.assert_blocked('CR_OUTPUT_OUTSIDE_SCRATCH', output_db=self.root / 'candidate.db')
        self.assert_blocked('CR_SCRATCH_OVERLAPS_INPUT', scratch_dir=self.root, output_db=None)
        for suffix in rehearsal.SIDECARS:
            with self.subTest(suffix=suffix):
                sidecar = self.source_db.with_name(self.source_db.name + suffix)
                sidecar.touch()
                self.assert_blocked('CR_SOURCE_SIDECAR_PRESENT')
                sidecar.unlink()
        link = self.source_db.with_name('linked.db')
        link.symlink_to(self.source_db)
        self.assert_blocked('CU_UNSAFE_FILE_TYPE', restored_db=link)
        link.unlink()
        os.link(self.source_db, link)
        self.assert_blocked('CU_UNSAFE_FILE', restored_db=link)
        link.unlink()
        os.mkfifo(link, 0o600)
        self.assert_blocked('CU_UNSAFE_FILE_TYPE', restored_db=link)
        self.assertFalse(list(self.scratch.iterdir()))
        destination_sidecar = self.output_db.with_name(self.output_db.name + '-wal')
        destination_sidecar.touch()
        self.assert_blocked('CR_OUTPUT_ALREADY_EXISTS')
        self.assertEqual(list(self.scratch.iterdir()), [destination_sidecar])

    def test_noncontiguous_history_refused_without_creating_output(self):
        with closing(rehearsal.open_db(self.source_db, writable=True)) as db:
            db.execute('UPDATE schema_migrations SET version=13 WHERE version=6')
        self.before = self.source_db.read_bytes()
        self.assert_blocked('CR_SCHEMA_HISTORY_INVALID')
        self.assertFalse(list(self.scratch.iterdir()))

    def test_modified_target_media_refused_before_staging(self):
        tampered = self.root / 'tampered-media'
        tampered.mkdir(mode=0o700)
        shutil.copyfile(self.target_media / 'media.sh', tampered / 'media.sh')
        (tampered / 'MEDIA.json').write_bytes(b'{}')
        self.assert_blocked('CU_MEDIA_PIN_MISMATCH', target_media=tampered)
        self.assertFalse(list(self.scratch.iterdir()))

    def test_failed_transaction_rolls_back_all_new_sql(self):
        scripts = (
            'CREATE TABLE parents (id INTEGER PRIMARY KEY);',
            'CREATE TABLE children (parent INTEGER REFERENCES parents(id));',
            'INSERT INTO children VALUES (10);',
        )
        with closing(rehearsal.open_db(self.source_db, writable=True)) as db:
            with self.assertRaises(rehearsal.preflight.Refused) as caught:
                rehearsal.apply_migrations(db, scripts)
            self.assertEqual(caught.exception.code, 'CR_FOREIGN_KEYS_FAILED')
            self.assertEqual(db.execute('PRAGMA foreign_keys').fetchone(), (1,))
            self.assertEqual(rehearsal.versions(db, 12), tuple(range(1, 13)))
            self.assertIsNone(db.execute("SELECT name FROM sqlite_schema WHERE name='parents'").fetchone())

    def test_apply_failure_drops_temporary_copy(self):
        failing_scripts = ('CREATE TABLE migration_work (id INT);', 'invalid SQL;', '')
        with patch.object(rehearsal, 'archive_migrations', return_value=failing_scripts):
            with self.assertRaises(sqlite3.OperationalError):
                rehearsal.rehearse(self.arguments(), {'checks': []})
        self.assertFalse(list(self.scratch.iterdir()))
        self.assertEqual(self.source_db.read_bytes(), self.before)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-media', required=True, type=Path)
    parser.add_argument('--target-media', required=True, type=Path)
    options, unittest_args = parser.parse_known_args()
    RehearsalTests.source_media = options.source_media.absolute()
    RehearsalTests.target_media = options.target_media.absolute()
    unittest.main(argv=[sys.argv[0], *unittest_args])
