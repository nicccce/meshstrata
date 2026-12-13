"""Verify signed B17 cold recovery while the caller holds the maintenance fence."""

from contextlib import closing, contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import stat
import time


CONFIG = '/etc/meshstrata-controller/controller.json'
STATE = '/var/lib/meshstrata-controller'
EXE = '/opt/meshstrata-controller/meshstrata-controller'
PROFILE = 'b16-egress-observe-fix-v1'
CONTROLLER_SHA256 = '76405fe7af272cd588c30108389b1b851c2bdc9f80beeadb309e366d3775b869'
COLD = '/secure/cold'
RESTORED = COLD + '/restored'
RESTORED_STATE = RESTORED + '/controller/state'
STAGED = COLD + '/snapshot-input'
TLS_FIELDS = ('tls_cert_file', 'tls_key_file', 'web_ca_file')
WRONG_KEY = 'BACKUP_INVALID_OR_WRONG_KEY'


class ColdRecoveryError(RuntimeError):
    """A cold recovery check failed. CLI output is recorded privately."""


def need(condition, reason):
    if not condition:
        raise ColdRecoveryError(reason)


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def write_private(path, data):
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'wb') as stream:
        stream.write(data)


def source_snapshot(root):
    """Capture installed files and directories, ignoring only access times."""
    snapshot = {}

    def visit(path):
        info = path.lstat()
        entry = (info.st_mode, info.st_uid, info.st_gid, info.st_nlink, info.st_ino, info.st_dev,
                 info.st_size, info.st_mtime_ns, info.st_ctime_ns)
        if stat.S_ISREG(info.st_mode):
            entry += (sha(path),)
        elif stat.S_ISLNK(info.st_mode):
            entry += (os.readlink(path),)
        else:
            need(stat.S_ISDIR(info.st_mode), 'unexpected installed artifact type')
            for child in path.iterdir():
                visit(child)
        snapshot[str(path.relative_to(root))] = entry

    for name in ('etc/meshstrata-controller', 'opt/meshstrata-controller', STATE.lstrip('/'),
                 'etc/systemd/system/meshstrata-controller.service'):
        visit(root / name)
    return snapshot


def run_recovery(instance, logs, label, action, *flags, expected_error=None):
    command = ['sh', '/media/source/media.sh', 'svc', action, *flags]
    if action == 'backup':
        # The original Recovery creates SQLite sidecars on read. Expose a locked,
        # byte-verified copy at the required path only to this CLI and its children.
        command = ['unshare', '--mount', '--propagation', 'private', 'sh', '-ec',
                   'mount --bind "$1" "$2"; test "$1" -ef "$2"; shift 2; exec "$@"',
                   '--', STAGED, STATE, *command]
    result = instance.run(*command, check=False, timeout=120)
    write_private(logs / (label + '.stdout'), result.stdout)
    write_private(logs / (label + '.stderr'), result.stderr)
    codes = {line.decode() for line in result.stderr.splitlines()
             if re.fullmatch(rb'(?:BACKUP|B17|RC|OFFLINE_MEDIA)_[A-Z0-9_]+', line)}
    if expected_error is not None:
        need(result.returncode == 1 and codes == {expected_error},
             f'{label} returned {result.returncode} with error codes {sorted(codes)}')
        return result.returncode
    need(result.returncode == 0,
         f'{label} returned {result.returncode} with error codes {sorted(codes)}')
    receipts = []
    binding_verified = False
    expected_action = 'keygen' if action == 'recovery-keygen' else action
    for line in result.stdout.splitlines():
        if not line.startswith(b'{'):
            continue
        try:
            row = json.loads(line)
        except ValueError as error:
            raise ColdRecoveryError(f'{label} returned invalid JSON') from error
        if row.get('action') == expected_action:
            receipts.append(row)
        if row.get('controller_delta_verified') is True and row.get('recovery_verified') is True:
            need(row.get('profile') == PROFILE and row.get('controller_sha256') == CONTROLLER_SHA256,
                 'unexpected signed Controller binding')
            binding_verified = True
    need(len(receipts) == 1 and binding_verified, f'{label} is missing its signed binding or receipt')
    return receipts[0]


def private_file(path, uid, gid):
    info = path.lstat()
    need(stat.S_ISREG(info.st_mode) and stat.S_IMODE(info.st_mode) == 0o600 and
         info.st_nlink == 1 and (info.st_uid, info.st_gid) == (uid, gid),
         'unexpected private file ownership or permissions')


@contextmanager
def restore_access(secure, cold, gid):
    """Let the original service GID traverse root-owned restore ancestors."""
    secure_info = secure.lstat()
    need(stat.S_ISDIR(secure_info.st_mode) and secure_info.st_uid == 0 and
         stat.S_IMODE(secure_info.st_mode) == 0o700, 'unexpected secure directory permissions')
    need(all(path.lstat().st_mode & 0o077 == 0 for path in secure.iterdir()),
         'secure directory contains an entry accessible to other accounts')
    cold_info = cold.lstat()
    try:
        for path in (cold, secure):
            os.chown(path, 0, gid)
            path.chmod(0o710)
        yield
    finally:
        for path, info in ((secure, secure_info), (cold, cold_info)):
            path.chmod(0o700)
            os.chown(path, info.st_uid, info.st_gid)


def observe_database(path, *, private_copy=None):
    """Use an immutable main DB, or a private observation copy for a committed WAL."""
    wal = path.with_name(path.name + '-wal')
    copied = False
    try:
        if wal.exists() and wal.stat().st_size:
            need(private_copy is not None, 'restored database has unexpected WAL data')
            private_copy.mkdir(mode=0o700)
            copied = True
            for source in (path, wal):
                target = private_copy / source.name
                with source.open('rb') as reader, os.fdopen(
                        os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'wb') as writer:
                    shutil.copyfileobj(reader, writer)
            uri = (private_copy / path.name).as_uri() + '?mode=ro'
        else:
            uri = path.as_uri() + '?mode=ro&immutable=1'

        with closing(sqlite3.connect(uri, uri=True)) as db:
            need(db.execute('PRAGMA integrity_check').fetchall() == [('ok',)] and
                 db.execute('PRAGMA foreign_key_check').fetchone() is None, 'cold database integrity failed')
            versions = db.execute('SELECT version FROM schema_migrations ORDER BY version').fetchall()
            need(versions == [(number,) for number in range(1, 13)], 'cold database is not exact schema 12')
            preserved = {}
            for table, order in (('app_metadata', 'key'), ('settings', 'id'),
                                 ('b01_administrator', 'id'), ('b01_auth_state', 'id'),
                                 ('b02_management_ca', 'singleton'), ('credentials', 'id')):
                preserved[table] = db.execute(f'SELECT * FROM {table} ORDER BY {order}').fetchall()
            need(len(preserved['settings']) == len(preserved['b02_management_ca']) ==
                 len(preserved['b01_administrator']) == 1 and preserved['b01_auth_state'] == [(1, 1)] and
                 any(key == 'instance_id' and value for key, value in preserved['app_metadata']),
                 'cold database identity or initialization is incomplete')
            sessions, current = db.execute('''SELECT COUNT(*), COUNT(CASE WHEN s.expires_at > ?
                       AND s.admin_revision = a.revision THEN 1 END)
                       FROM b01_sessions s JOIN b01_administrator a ON a.id = s.admin_id''',
                                           (int(time.time()),)).fetchone()
            return preserved, sessions, current
    finally:
        if copied:
            shutil.rmtree(private_copy)


def check_restored_config(root, source, uid, gid):
    restored = json.loads((root / RESTORED.lstrip('/') / 'controller/config.json').read_bytes())
    need(source['state_dir'] == STATE and restored['state_dir'] == RESTORED_STATE and
         source['secure'].get('bootstrap_file') and not restored['secure'].get('bootstrap_file'),
         'restored configuration did not relocate state or disable bootstrap')
    before, after = source['secure'], restored['secure']
    need(before['key_files'] and before['key_files'].keys() == after['key_files'].keys() and
         before['current_key_id'] in before['key_files'], 'restored master key references differ')
    materials = [(before[field], after[field]) for field in TLS_FIELDS]
    materials.extend((path, after['key_files'][key]) for key, path in before['key_files'].items())
    seen = set()
    for original, recovered in materials:
        need(re.fullmatch(re.escape(RESTORED) + r'/controller/files/f[0-9]{3}', recovered) and recovered not in seen,
             'restored material path is unexpected')
        seen.add(recovered)
        source_file, restored_file = (root / path.lstrip('/') for path in (original, recovered))
        private_file(source_file, uid, gid)
        private_file(restored_file, uid, gid)
        need(source_file.read_bytes() == restored_file.read_bytes(), 'restored TLS or master key material differs')

    relocated = {'bootstrap_file', 'key_files', *TLS_FIELDS}
    for config in (source, restored):
        config.pop('state_dir')
        for field in relocated:
            config['secure'].pop(field, None)
    need(source == restored, 'restored Controller identity settings differ')


@contextmanager
def locked_source(state):
    """Exclude Controller and other Recovery processes on the installed state."""
    lock = state/'process.lock'
    info = state.lstat()
    private_file(lock, info.st_uid, info.st_gid)
    fd = os.open(lock, os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        need(os.path.samestat(os.fstat(fd), lock.lstat()), 'Controller lock was replaced')
        yield
        need(os.path.samestat(os.fstat(fd), lock.lstat()), 'Controller lock changed during maintenance')
    finally:
        os.close(fd)


def stage_state(state, dest):
    """Copy the stopped tree, including any committed WAL, without sharing inodes."""
    def describe(folder):
        entries = {}
        for path in [folder, *folder.rglob('*')]:
            info = path.lstat()
            need(stat.S_ISDIR(info.st_mode) or (stat.S_ISREG(info.st_mode) and info.st_nlink == 1),
                 'unexpected cold state entry')
            digest = sha(path) if stat.S_ISREG(info.st_mode) else None
            entries[path.relative_to(folder)] = (info.st_mode, info.st_uid, info.st_gid, info.st_size if digest else 0, digest)
        return entries

    expected = describe(state)
    need(not os.path.lexists(dest), 'backup staging target exists')
    need(shutil.disk_usage(dest.parent).free >= sum(row[3] for row in expected.values()) + (8 << 20),
         'insufficient space for backup input')
    shutil.copytree(state, dest, symlinks=True)
    for name, (_, uid, gid, _, _) in expected.items():
        os.chown(dest/name, uid, gid, follow_symlinks=False)
        need(not os.path.samestat((state/name).lstat(), (dest/name).lstat()), 'shared staging inode')
    need(describe(dest) == expected, 'staged source differs from installed state')


def verify_cold(instance, root, out):
    """Take and verify a Controller-only backup; leave the restored DB for rehearsal."""
    logs = out / 'cold-recovery-cli'
    logs.mkdir(mode=0o700)
    need(sha(root / EXE.lstrip('/')) == CONTROLLER_SHA256, 'unexpected installed Controller executable')
    config = json.loads((root / CONFIG.lstrip('/')).read_bytes())
    state = root / STATE.lstrip('/')
    ownership = state.lstat()
    uid, gid = ownership.st_uid, ownership.st_gid
    need(uid > 0 and gid > 0, 'missing original Controller service ownership')
    cold = root / COLD.lstrip('/')
    cold.mkdir(mode=0o700)
    for name in ('keys', 'archives'):
        (cold / name).mkdir(mode=0o700)
    key, wrong_key, archive = (COLD + suffix for suffix in ('/keys/recovery.key', '/keys/wrong.key', '/archives/controller.msb'))
    denied = COLD + '/wrong-key-target'
    baseline = source_snapshot(root)
    error = None
    try:
        original_data, original_sessions, live_sessions = observe_database(
            state / 'controller.db', private_copy=cold / 'source-observation')
        need(original_sessions > 0 and live_sessions > 0, 'source has no current persisted administrator session')
        for label, path in (('keygen', key), ('wrong-keygen', wrong_key)):
            receipt = run_recovery(instance, logs, label, 'recovery-keygen', '--output', path)
            need(receipt.get('status') == 'created', 'recovery keygen did not report creation')
            private_file(root / path.lstrip('/'), 0, 0)
        key_bytes, wrong_bytes = ((root / path.lstrip('/')).read_bytes() for path in (key, wrong_key))
        need(len(key_bytes) == len(wrong_bytes) == 32 and key_bytes != wrong_bytes,
             'Recovery did not generate two distinct 32-byte keys')
        stage_state(state, root / STAGED.lstrip('/'))
        backup = run_recovery(instance, logs, 'backup', 'backup', '--key-file', key, '--output', archive,
                              '--ack-services-stopped')
        archive_file = root / archive.lstrip('/')
        private_file(archive_file, 0, 0)
        with archive_file.open('rb') as stream:
            need(stream.read(12) == b'MSRECOVERY\x00\x01', 'archive is missing the encrypted recovery header')
        digest = sha(archive_file)
        need(backup.get('components') == 1 and not backup.get('node_views') and
             backup.get('archive_sha256') == digest and backup.get('backup_id'), 'cold backup receipt differs')

        for path in (denied, RESTORED):
            need(not os.path.lexists(root / path.lstrip('/')), 'Recovery restore target already exists')
        wrong_exit = run_recovery(instance, logs, 'wrong-key-restore', 'restore', '--input', archive,
                                  '--key-file', wrong_key, '--target', denied, '--ack-snapshot-boundary',
                                  expected_error=WRONG_KEY)
        need(not os.path.lexists(root / denied.lstrip('/')), 'wrong recovery key left restore output')
        with restore_access(cold.parent, cold, gid):
            restore = run_recovery(instance, logs, 'restore', 'restore', '--input', archive, '--key-file', key,
                                   '--target', RESTORED, '--ack-snapshot-boundary')
        need(restore.get('components') == 1 and not restore.get('node_views') and
             restore.get('target') == RESTORED and restore.get('admin_sessions_invalidated') is True and
             restore.get('archive_sha256') == digest and restore.get('backup_id') == backup['backup_id'] and
             restore.get('snapshot_at') == backup.get('snapshot_at') and sha(archive_file) == digest,
             'empty-target recovery receipt differs from backup')
        restored_db = root / RESTORED_STATE.lstrip('/') / 'controller.db'
        private_file(restored_db, uid, gid)
        restored_data, restored_sessions, _ = observe_database(restored_db)
        need(restored_sessions == 0, 'restored administrator sessions remain')
        need(original_data == restored_data, 'restored database identity, settings, or credentials differ')
        check_restored_config(root, config, uid, gid)
    except BaseException as caught:
        error = caught
        raise
    finally:
        after = source_snapshot(root)
        if baseline != after:
            differences = sorted(path for path in baseline.keys() | after.keys()
                                 if baseline.get(path) != after.get(path))
            write_private(logs / 'source-changes.json', json.dumps(differences).encode() + b'\n')
            if error is None:
                raise ColdRecoveryError('signed Recovery changed source installation artifacts')
            error.add_note('Source installation changed during signed Recovery. See private artifact list.')

    return dict(profile=PROFILE, recovery_cli='signed_original', schema=12, backup_input='verified_staged_state',
                keygen_exit=0, backup_exit=0, restore_exit=0, components=1,
                encrypted_backup=True, wrong_key_exit=wrong_exit, wrong_key_error=WRONG_KEY,
                wrong_key_target_absent=True, empty_target_restored=True, source_unchanged=True,
                source_admin_session_present=True, restored_admin_sessions=restored_sessions,
                admin_sessions_invalidated=True, bootstrap_disabled=True,
                identity_and_settings_preserved=True, master_keys_preserved=True, tls_material_preserved=True)
