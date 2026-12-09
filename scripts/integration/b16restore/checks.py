"""Observe native persisted policy and real cold database, without modifying either."""
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import stat

POLICY = Path('logs/.managed-policy.json')


def policy(state):
    path = Path(state) / POLICY
    meta = path.lstat()
    assert stat.S_ISREG(meta.st_mode) and stat.S_IMODE(meta.st_mode) == 0o600
    assert meta.st_uid == os.geteuid() and meta.st_nlink == 1
    raw = path.read_bytes()
    assert len(raw) <= 4096
    record = json.loads(raw)
    return dict(sha256=hashlib.sha256(raw).hexdigest(), revision=record['command']['revision'],
        authority=record['command']['authority'], policy=record['command']['policy'],
        debug_until=record['command']['debug_until'], boot_id=record['boot_id'],
        deadline_boot_ns=record['deadline_boot_ns'], consumed=record['consumed'],
        restart_ended=record['restart_ended'])


def cold_database(path, schema):
    connection = sqlite3.connect('file:' + str(Path(path).resolve()) + '?mode=ro', uri=True)
    connection.row_factory = sqlite3.Row
    try:
        assert connection.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
        assert not connection.execute('PRAGMA foreign_key_check').fetchall()
        versions = [r[0] for r in connection.execute('SELECT version FROM schema_migrations ORDER BY version')]
        assert versions == list(range(1, schema + 1))
        result = dict(schema=versions)
        if schema == 15:
            result['settings'] = dict(connection.execute('''SELECT revision,log_level,log_file_bytes,
                log_files,log_total_bytes,log_retention_seconds FROM settings WHERE id=1''').fetchone())
            result['activation'] = dict(connection.execute('SELECT configured,debug_until FROM b16_log_policy WHERE id=1').fetchone())
            rows = [tuple(row) for row in connection.execute('''SELECT request_key,fingerprint,
                operation_revision,created_at FROM b16_log_requests ORDER BY request_key''')]
            result['request_rows'] = len(rows)
            result['requests_sha256'] = hashlib.sha256(json.dumps(rows,separators=(',',':')).encode()).hexdigest()
        return result
    finally:
        connection.close()


def restored_logs(state):
    directory = Path(state) / 'logs'
    assert directory.is_dir()
    assert {p.name for p in directory.iterdir()} == {'.managed-policy.json'}, 'stream/lock/temp included in restore'
