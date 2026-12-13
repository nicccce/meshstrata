#!/usr/bin/env python3
"""Exercise a single isolated Controller maintenance window without switching the installation."""
from contextlib import closing
import importlib.util
import json
import os
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('cu_single', HERE.parent/'single/run.py')
single = importlib.util.module_from_spec(spec)
spec.loader.exec_module(single)
from guard import fenced, verify_offline  # noqa: E402
from recovery import locked_source, restore_access, verify_cold  # noqa: E402

RESTORE = '/secure/cold/restored/controller'
GUEST_BINARY = '/opt/cu-candidate'
TRIAL = 'cu-restored-copy.service'


class HTTPS:
    """Use the host curl inside the isolated network, with local CA and private cookie files."""
    def __init__(self, instance, out):
        self.instance = instance
        self.ca = out/'tls/ca.pem'

    def request(self, path, *, cookies=None, login=None):
        args = ['nsenter', '--target', single.wait(self.instance.pid), '--net',
                'curl', '--noproxy', '*', '--silent', '--show-error', '--cacert', self.ca,
                '--max-time', '8', '--write-out', '\n%{http_code}', '-H', 'Origin: '+single.INTERFACE]
        data = None
        if cookies:
            args.extend(['--cookie-jar' if login else '--cookie', cookies])
        if login:
            args.extend(['-H', 'Content-Type: application/json', '--data-binary', '@-'])
            data = json.dumps(dict(username='admin', password=login)).encode()
        result = single.command(*args, single.INTERFACE+path, stdin=data, check=False)
        if result.returncode:
            return None, None
        raw, code = result.stdout.rsplit(b'\n', 1)
        return int(code), raw

    def ready(self):
        single.wait(lambda: self.request('/readyz')[0] == 200, limit=20)

    def authenticate(self, cookies, password):
        assert self.request('/api/v1/auth/login', cookies=cookies, login=password)[0] == 204
        return self.session(cookies)

    def session(self, cookies):
        status, body = self.request('/api/v1/auth/session', cookies=cookies)
        assert status == 200
        value = json.loads(body)
        assert value['username'] == 'admin' and value['csrf_token']
        return value['csrf_token']


def inspect_db(db, version):
    assert all(not os.path.lexists(str(db)+suffix) for suffix in ('-wal', '-shm', '-journal'))
    with closing(sqlite3.connect(db.as_uri()+'?mode=ro&immutable=1', uri=True)) as connection:
        assert connection.execute('PRAGMA integrity_check').fetchall() == [('ok',)]
        assert not connection.execute('PRAGMA foreign_key_check').fetchall()
        history = connection.execute('SELECT version FROM schema_migrations ORDER BY version').fetchall()
        assert history == [(n,) for n in range(1, version+1)]
        identity = connection.execute("SELECT value FROM app_metadata WHERE key='instance_id'").fetchone()
        settings = connection.execute('SELECT * FROM settings WHERE id=1').fetchone()
        assert identity and identity[0] and settings
        return identity, settings


def exercise_copy(instance, root, client, password, original, trial_cookie):
    """Let the verified target Go binary migrate only the disposable restore, never the installed DB."""
    restore = root/RESTORE.lstrip('/')
    db = restore/'state/controller.db'
    before = inspect_db(db, 12)
    assert json.loads((restore/'config.json').read_text())['state_dir'] == RESTORE+'/state'
    source = root/'var/lib/meshstrata-controller'
    uid, gid = source.stat().st_uid, source.stat().st_gid
    assert uid and gid and db.stat().st_uid == uid
    pins = json.loads((root/'preflight/profiles.json').read_text())['target']
    binary = root/GUEST_BINARY.lstrip('/')
    with (root/'media/target'/pins['roles']['controller']['path']/'meshstrata-controller').open('rb') as src:
        with binary.open('xb') as dest:
            shutil.copyfileobj(src, dest)
    binary.chmod(0o755)
    assert single.qa.sha(binary) == pins['controller_sha256']
    secure = root/'secure'
    assert secure.stat().st_uid == secure.stat().st_gid == 0 and secure.stat().st_mode & 0o777 == 0o700
    try:
        with restore_access(secure, secure/'cold', gid):
            instance.run('systemd-run', '--unit='+TRIAL, '--uid='+str(uid), '--gid='+str(gid),
                         '-p', 'Type=exec', '-p', 'RuntimeMaxSec=50s', '-p', 'NoNewPrivileges=yes',
                         '-p', 'InaccessiblePaths=/var/lib/meshstrata-controller /etc/meshstrata-controller',
                         '-p', 'StandardOutput=null', '-p', 'StandardError=null',
                         GUEST_BINARY, 'run', '-config', RESTORE+'/config.json')
            try:
                client.ready()
                pid = instance.run('systemctl', 'show', TRIAL, '--property=MainPID', '--value').stdout.strip()
                assert pid.isdigit() and int(pid) > 1
                exe = '/proc/'+pid.decode()+'/exe'
                assert instance.run('readlink', exe).stdout.strip().decode() == GUEST_BINARY
                assert instance.run('sha256sum', exe).stdout.split()[0].decode() == pins['controller_sha256']
                for original_path in ('/var/lib/meshstrata-controller', '/etc/meshstrata-controller'):
                    hidden = '/proc/'+pid.decode()+'/root'+original_path
                    actual = instance.run('stat', '-Lc', '%d:%i', original_path).stdout
                    masked = instance.run('stat', '-Lc', '%d:%i %a', hidden).stdout.split()
                    assert masked[0] != actual.strip() and masked[1] == b'0'
                assert client.request('/api/v1/auth/session', cookies=original)[0] == 401
                client.authenticate(trial_cookie, password)
            finally:
                instance.run('systemctl', 'stop', TRIAL, timeout=35)
    finally:
        binary.unlink()
    verify_offline(instance)
    assert inspect_db(db, 15) == before
    return dict(target_binary_sha256=pins['controller_sha256'], standalone_copy=True,
                source_paths_inaccessible=True, schema_before=12, schema_after=15,
                integrity_and_foreign_keys=True, identity_and_settings_preserved=True,
                readyz=200, old_session=401, admin_login=204, new_session=200)


class SimulatedAbort(Exception):
    pass


def exercise(instance, root, out, password):
    """Verify a fenced cold backup and start the new Controller only on an isolated restored copy."""
    client = HTTPS(instance, out)
    with tempfile.TemporaryDirectory(dir=out) as temp:
        original, trial = Path(temp)/'original', Path(temp)/'trial'
        token = client.authenticate(original, password)
        # Exercise exception cleanup separately. The success path must reacquire the same installer lock.
        try:
            with fenced(instance, root, out) as interrupted:
                raise SimulatedAbort()
        except SimulatedAbort:
            pass
        client.ready()
        assert interrupted['original_service_restored'] and client.session(original) == token
        with fenced(instance, root, out) as window, locked_source(root/'var/lib/meshstrata-controller'):
            cold = verify_cold(instance, root, out)
            verify_offline(instance)
            before = single.qa.snapshot(root)
            copy = exercise_copy(instance, root, client, password, original, trial)
            assert before == single.qa.snapshot(root), 'installed state changed during copy trial'
        client.ready()
        assert client.session(original) == token
        assert client.request('/api/v1/auth/session', cookies=trial)[0] == 401
        report = dict(maintenance_abort_recovered=True, original_login=204, guard=window, cold=cold,
                      original_process_lock_held=True,
                      migrated_copy=copy, installed_snapshot_unchanged_during_trial=True,
                      original_readyz=200, original_session_preserved=True, trial_session_on_original=401,
                      installed_upgrade_performed=False, upgrade_allowed=False)
        encoded = json.dumps(report).encode()
        assert token.encode() not in encoded and password.encode() not in encoded
        return report


if __name__ == '__main__':
    single.main(maintenance=exercise)
