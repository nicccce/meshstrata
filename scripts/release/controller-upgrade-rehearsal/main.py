#!/usr/bin/env python3
"""Rehearse the fixed Controller schema 12→15 migration on an offline Recovery copy."""
import argparse
from contextlib import closing
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import signal
import sqlite3
import subprocess
import sys
import tarfile
import tempfile

sys.dont_write_bytecode = True
PREFLIGHT = Path(__file__).resolve().parents[1] / 'controller-upgrade-preflight'
module = importlib.util.spec_from_file_location('controller_upgrade_preflight', PREFLIGHT / 'main.py')
preflight = importlib.util.module_from_spec(module)
module.loader.exec_module(preflight)
need = preflight.need

MIGRATION_NAMES = (
    '013_b13_node_metadata.sql',
    '014_b13_location.sql',
    '015_b16_log_policy.sql',
)
SIDECARS = ('-wal', '-shm', '-journal')
BUSINESS_TABLES = {
    'app_metadata', 'b01_administrator', 'b01_auth_state', 'b01_sessions',
    'b02_management_ca', 'credentials', 'nodes', 'settings', 'subscriptions',
    'subscription_download_credentials', 'tasks', 'i03_v2_tasks', 'i04_setup_plans',
}


def absolute(path):
    path = path.absolute()
    need('..' not in path.parts, 'CR_NONCANONICAL_PATH')
    return path


def reject_sidecars(path, code):
    for suffix in SIDECARS:
        need(not os.path.lexists(str(path) + suffix), code)


def source_stamp(path):
    info = preflight.metadata(path, mode=0o600)
    reject_sidecars(path, 'CR_SOURCE_SIDECAR_PRESENT')
    return preflight.stamp(info)


def read_source(path, expected, destination=None):
    """Hash the source while optionally creating the private byte-for-byte staging copy."""
    need(source_stamp(path) == expected, 'CR_SOURCE_CHANGED')
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    with os.fdopen(fd, 'rb') as stream:
        need(preflight.stamp(os.fstat(stream.fileno())) == expected, 'CR_SOURCE_CHANGED')
        if destination is None:
            digest = hashlib.file_digest(stream, 'sha256').digest()
        else:
            h = hashlib.sha256()
            output = os.open(destination, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_CLOEXEC, 0o600)
            with os.fdopen(output, 'wb') as copy:
                for block in iter(lambda: stream.read(1 << 20), b''):
                    h.update(block)
                    copy.write(block)
            digest = h.digest()
        need(preflight.stamp(os.fstat(stream.fileno())) == expected, 'CR_SOURCE_CHANGED')
    need(source_stamp(path) == expected, 'CR_SOURCE_CHANGED')
    return digest


def archive_migrations(release, names):
    files = {'controller/internal/storage/migrations/' + name: name for name in names}
    path = release['roles']['node'] / 'source.tar.gz'
    before = preflight.stamp(preflight.metadata(path))
    scripts = {}
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    with os.fdopen(fd, 'rb') as archive_file:
        need(preflight.stamp(os.fstat(archive_file.fileno())) == before, 'CR_TARGET_ARCHIVE_CHANGED')
        with tarfile.open(fileobj=archive_file, mode='r|gz') as archive:
            for member in archive:
                if member.name not in files:
                    continue
                name = files[member.name]
                need(member.isfile() and 0 < member.size <= 1 << 20 and name not in scripts,
                     'CR_TARGET_MIGRATION_INVALID')
                body = archive.extractfile(member).read()
                need(hashlib.sha256(body).hexdigest() == release['migrations'][name],
                     'CR_TARGET_MIGRATION_DIGEST')
                scripts[name] = body.decode('utf-8')
        need(preflight.stamp(os.fstat(archive_file.fileno())) == before, 'CR_TARGET_ARCHIVE_CHANGED')
    need(preflight.stamp(path.lstat()) == before, 'CR_TARGET_ARCHIVE_CHANGED')
    need(len(scripts) == len(files), 'CR_TARGET_MIGRATION_MISSING')
    return [scripts[name] for name in names]


def open_db(path, writable=False):
    options = '?mode=rw' if writable else '?mode=ro&immutable=1'
    return sqlite3.connect(path.as_uri() + options, uri=True, timeout=5, isolation_level=None)


def setup_connection(db):
    db.execute('PRAGMA trusted_schema=OFF')
    db.execute('PRAGMA temp_store=MEMORY')


def versions(db, expected):
    # Limit rejects an oversized history without reading rows beyond the extra record.
    rows = tuple(row[0] for row in db.execute(
        'SELECT version FROM schema_migrations ORDER BY version LIMIT ?', (expected + 1,)))
    need(all(type(version) is int for version in rows) and rows == tuple(range(1, expected + 1)),
         'CR_SCHEMA_HISTORY_INVALID')
    return rows


def check_integrity(db):
    need(db.execute('PRAGMA integrity_check(1)').fetchone() == ('ok',), 'CR_INTEGRITY_FAILED')
    check_fks(db)


def check_fks(db):
    with closing(db.execute('PRAGMA foreign_key_check')) as rows:
        need(rows.fetchone() is None, 'CR_FOREIGN_KEYS_FAILED')


def inventory(db, old=None):
    entries = set(db.execute("""
        SELECT type, name, tbl_name, sql FROM sqlite_schema
        WHERE name NOT GLOB 'sqlite_*'
    """))
    tables = {name for kind, name, _, _ in entries if kind == 'table'}
    if old:
        need(old['entries'] <= entries, 'CR_ORIGINAL_SCHEMA_CHANGED')
        tables = old['counts'].keys()
    else:
        need(BUSINESS_TABLES <= tables, 'CR_REQUIRED_BUSINESS_TABLE_MISSING')
        tables.remove('schema_migrations')
    counts = {}
    for name in sorted(tables):
        # The name was read from the DB. Restrict it before identifier interpolation.
        need(re.fullmatch('[a-z0-9_]+', name), 'CR_TABLE_NAME_INVALID')
        counts[name] = db.execute(f'SELECT count(*) FROM "{name}"').fetchone()[0]
    settings = tuple(db.execute('SELECT * FROM settings ORDER BY id LIMIT 2'))
    need(len(settings) == 1 and settings[0][0] == 1, 'CR_SETTINGS_INVALID')
    history = tuple(db.execute('SELECT version, applied_at FROM schema_migrations WHERE version <= 12 ORDER BY version'))
    metadata = tuple(db.execute("SELECT value FROM app_metadata WHERE key='instance_id'"))
    need(len(metadata) == 1 and bool(metadata[0][0]), 'CR_INSTANCE_ID_INVALID')
    need(db.execute('SELECT initialized FROM b01_auth_state WHERE id=1').fetchone() == (1,) and
         counts['b01_administrator'] == 1 and counts['b01_sessions'] == 0, 'CR_SOURCE_RESTORE_STATE_INVALID')
    if old:
        need(settings == old['settings'], 'CR_SETTINGS_CHANGED')
        need(counts == old['counts'] and metadata == old['metadata'], 'CR_BUSINESS_DATA_CHANGED')
        need(history == old['history'], 'CR_ORIGINAL_HISTORY_CHANGED')
    return dict(entries=entries, counts=counts, settings=settings, history=history, metadata=metadata)


def target_defaults(db):
    expected_empty = (
        'b13_node_metadata', 'b13_node_tags', 'b13_location_cache', 'b13_node_location', 'b16_log_requests',
    )
    for name in expected_empty:
        need(db.execute(f'SELECT 1 FROM {name} LIMIT 1').fetchone() is None, 'CR_TARGET_DEFAULTS_INVALID')
    location = tuple(db.execute(
        'SELECT id, revision, enabled, credential_ref, updated_at FROM b13_location_settings LIMIT 2'))
    logs = tuple(db.execute('SELECT id, configured, debug_until FROM b16_log_policy LIMIT 2'))
    need(location == ((1, 1, 0, None, '1970-01-01T00:00:00Z'),) and logs == ((1, 0, None),),
         'CR_TARGET_DEFAULTS_INVALID')


def apply_migrations(db, scripts):
    # Separate execute() calls preserve the transaction. executescript() can commit
    # a pending transaction implicitly in Python's legacy transaction mode.
    db.execute('PRAGMA foreign_keys=OFF')
    try:
        db.execute('BEGIN')
        versions(db, 12)
        for version, body in enumerate(scripts, 13):
            start = 0
            for end, char in enumerate(body, 1):
                if char == ';' and sqlite3.complete_statement(body[start:end]):
                    db.execute(body[start:end])
                    start = end
            need(not body[start:].strip(), 'CR_MIGRATION_STATEMENT_INCOMPLETE')
            db.execute('INSERT INTO schema_migrations (version) VALUES (?)', (version,))
        check_fks(db)
        db.commit()
    finally:
        db.rollback()
        db.execute('PRAGMA foreign_keys=ON')


def output_available(path):
    need(not os.path.lexists(path), 'CR_OUTPUT_ALREADY_EXISTS')
    reject_sidecars(path, 'CR_OUTPUT_ALREADY_EXISTS')


def rehearse(args, result):
    need(args.ack_offline_restored_copy, 'CR_OFFLINE_RESTORED_COPY_ACK_REQUIRED')
    source_path, scratch = absolute(args.restored_db), absolute(args.scratch_dir)
    source_media, target_media = absolute(args.source_media), absolute(args.target_media)
    need(not source_path.is_relative_to(preflight.STATE), 'CR_LIVE_STATE_PATH')
    preflight.metadata(source_path.parent, mode=0o700, directory=True)
    preflight.metadata(scratch, uid=os.geteuid(), mode=0o700, directory=True)
    need(not any(scratch.is_relative_to(path) or path.is_relative_to(scratch)
                 for path in (source_path.parent, source_media, target_media)),
         'CR_SCRATCH_OVERLAPS_INPUT')
    output = absolute(args.output_db) if args.output_db else None
    if output is not None:
        need(output != source_path, 'CR_OUTPUT_EQUALS_SOURCE')
        need(output.parent == scratch, 'CR_OUTPUT_OUTSIDE_SCRATCH')
        output_available(output)
    stamp = source_stamp(source_path)
    need(shutil.disk_usage(scratch).free >= 2 * stamp[2] + (4 << 20), 'CR_SCRATCH_SPACE_INSUFFICIENT')

    pins = preflight.decode(preflight.file_read(PREFLIGHT / 'profiles.json', 1 << 20))
    source = preflight.verify_medium(source_media, pins['source'])
    target = preflight.verify_medium(target_media, pins['target'])
    need(all(target['migrations'].get(name) == digest for name, digest in source['migrations'].items()),
         'CR_MIGRATION_PREFIX_CHANGED')
    need(set(target['migrations']) - set(source['migrations']) == set(MIGRATION_NAMES),
         'CR_TARGET_MIGRATION_SET')
    scripts = archive_migrations(target, MIGRATION_NAMES)
    result['checks'].append('fixed_media_and_target_migrations_verified')

    with tempfile.TemporaryDirectory(prefix='controller-schema-rehearsal-', dir=scratch) as temporary:
        working = Path(temporary) / 'copy.db'
        before_digest = read_source(source_path, stamp, working)
        with working.open('rb') as copied:
            need(hashlib.file_digest(copied, 'sha256').digest() == before_digest, 'CR_INITIAL_COPY_MISMATCH')
        with closing(open_db(working, writable=True)) as db:
            setup_connection(db)
            versions(db, 12)
            check_integrity(db)
            original = inventory(db)
            result['checks'].append('source_copy_schema12_integrity_and_foreign_keys_verified')
            need(db.execute('PRAGMA journal_mode=WAL').fetchone() == ('wal',), 'CR_SCRATCH_WAL_UNAVAILABLE')
            apply_migrations(db, scripts)
            need(db.execute('PRAGMA foreign_keys').fetchone() == (1,), 'CR_FOREIGN_KEYS_DISABLED')
            versions(db, 15)
            check_integrity(db)
            inventory(db, original)
            target_defaults(db)
            # The portable output is a standalone DB, without a copied or pending WAL.
            need(db.execute('PRAGMA wal_checkpoint(TRUNCATE)').fetchone() == (0, 0, 0),
                 'CR_SCRATCH_CHECKPOINT_FAILED')
            need(db.execute('PRAGMA journal_mode=DELETE').fetchone() == ('delete',),
                 'CR_SCRATCH_JOURNAL_MODE_FAILED')
        reject_sidecars(working, 'CR_COPY_SIDECAR_PRESENT')
        result['checks'].extend(('schema15_integrity_and_foreign_keys_verified',
                                 'original_settings_history_schema_and_business_counts_preserved',
                                 'schema15_defaults_verified'))
        # The matching initial copy had exact schema12 history. Verifying the
        # source bytes again proves its history stayed the same without opening it in SQLite.
        need(read_source(source_path, stamp) == before_digest, 'CR_SOURCE_CHANGED')
        result['checks'].append('source_bytes_and_schema12_unchanged')
        if output is not None:
            output_available(output)
            try:
                os.link(working, output)
            except FileExistsError as exc:
                raise preflight.Refused('CR_OUTPUT_ALREADY_EXISTS') from exc

    result.update(status='passed', source_schema=12, copy_schema=15, copy_retained=output is not None)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-media', type=Path, required=True)
    parser.add_argument('--target-media', type=Path, required=True)
    parser.add_argument('--restored-db', type=Path, required=True, help='stopped standalone old Recovery controller.db')
    parser.add_argument('--scratch-dir', type=Path, required=True, help='existing private 0700 workspace, separate from the restore')
    parser.add_argument('--output-db', type=Path, help='optional new direct child of the scratch directory')
    parser.add_argument('--ack-offline-restored-copy', action='store_true',
                        help='attest the input is a stopped schema12 Controller DB restored and verified by old Recovery')
    args = parser.parse_args()
    result = dict(contract='meshstrata.controller-upgrade-rehearsal.v1', mode='offline_copy_only', status='blocked',
                  upgrade_allowed=False, copy_retained=False, checks=[])

    def interrupted(signum, frame):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, interrupted)
    try:
        rehearse(args, result)
    except preflight.Refused as error:
        result['error_code'] = error.code
    except sqlite3.Error:
        result['error_code'] = 'CR_SQLITE_OPERATION_FAILED'
    except (OSError, UnicodeError, ValueError, KeyError, tarfile.TarError, subprocess.TimeoutExpired):
        result['error_code'] = 'CR_INPUT_OR_IO_FAILED'
    except KeyboardInterrupt:
        result['error_code'] = 'CR_INTERRUPTED'
    print(json.dumps(result, sort_keys=True, indent=2))
    return 0 if result['status'] == 'passed' else 3


if __name__ == '__main__':
    raise SystemExit(main())
