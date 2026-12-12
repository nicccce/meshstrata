"""Private TLS, persisted state and native-service observations."""
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import ssl
import stat
import subprocess
import time

from environment import sha


def wait(function, seconds=35):
    end = time.monotonic() + seconds
    last = None
    while time.monotonic() < end:
        try:
            value = function()
            if value:
                return value
        except (OSError, AssertionError, ValueError) as error:
            last = type(error).__name__
        time.sleep(.2)
    raise RuntimeError('bounded owned-instance wait: ' + str(last))


def tls(folder):
    folder.mkdir(mode=0o700)
    (folder/'ext.cnf').write_text('subjectAltName=IP:127.0.0.1\nbasicConstraints=critical,CA:FALSE\n'
        'keyUsage=critical,digitalSignature\nextendedKeyUsage=serverAuth\n')
    commands = [
        ['req','-x509','-newkey','ec','-pkeyopt','ec_paramgen_curve:P-256','-nodes',
         '-keyout',folder/'ca.key','-out',folder/'ca.pem','-days','2','-subj','/CN=B16 platform owned CA',
         '-addext','basicConstraints=critical,CA:TRUE','-addext','keyUsage=critical,keyCertSign,cRLSign'],
        ['req','-new','-newkey','ec','-pkeyopt','ec_paramgen_curve:P-256','-nodes',
         '-keyout',folder/'web.key','-out',folder/'web.csr','-subj','/CN=127.0.0.1'],
        ['x509','-req','-in',folder/'web.csr','-CA',folder/'ca.pem','-CAkey',folder/'ca.key',
         '-CAcreateserial','-out',folder/'web.pem','-days','1','-extfile',folder/'ext.cnf']]
    for args in commands:
        subprocess.run(['openssl', *map(str,args)], capture_output=True, check=True, timeout=15)
    return hashlib.sha256(ssl.PEM_cert_to_DER_cert((folder/'ca.pem').read_text())).hexdigest()


def processes(instance, binary=None):
    found = []
    for path in Path('/proc').iterdir():
        if not path.name.isdigit():
            continue
        try:
            if Path(os.readlink(path/'root')) != instance.root:
                continue
            name = Path(os.readlink(path/'exe')).name
            if name not in ('meshstrata-controller','meshstrata-agent','mihomo') or (binary and name != binary):
                continue
            uid = int(next(row.split()[1] for row in (path/'status').read_text().splitlines() if row.startswith('Uid:')))
            null = all(stat.S_ISCHR((path/'fd'/str(fd)).stat().st_mode)
                and (path/'fd'/str(fd)).stat().st_rdev == os.makedev(1,3) for fd in (1,2))
            found.append(dict(pid=int(path.name),name=name,uid=uid,sha256=sha(path/'exe'),stdout_stderr_null=null))
        except (OSError, ValueError, StopIteration):
            pass
    return found


def snapshot(instance, role, digest):
    name = 'meshstrata-' + role
    rows = wait(lambda: processes(instance,name))
    assert len(rows) == 1 and rows[0]['sha256'] == digest and rows[0]['uid'] != 0
    assert rows[0]['stdout_stderr_null']
    account = next(row.split(':')[0] for row in (instance.root/'etc/passwd').read_text().splitlines()
        if int(row.split(':')[2]) == rows[0]['uid'])
    unit = 'meshstrata-' + ('node' if role == 'agent' else role)
    if instance.platform == 'ubuntu':
        result = instance.cli('systemctl','show',unit,
            '--property=ActiveState,SubState,User,MainPID,StandardOutput,StandardError')
        status = dict(row.split('=',1) for row in result.stdout.decode().splitlines())
        assert status['ActiveState'] == 'active' and status['SubState'] == 'running'
        assert status['User'] == account
        template = instance.root/'etc/systemd/system'/(unit+'.service')
    else:
        result = instance.cli('rc-service',unit,'status')
        status = dict(exit_code=result.returncode, text=result.stdout.decode().strip())
        template = instance.root/'etc/init.d'/unit
    return dict(process=rows[0],account=account,manager=status,template_sha256=sha(template))


def managed(state):
    path = state/'logs/.managed-policy.json'
    meta = path.lstat()
    assert stat.S_ISREG(meta.st_mode) and stat.S_IMODE(meta.st_mode) == 0o600 and meta.st_nlink == 1
    assert meta.st_uid == state.stat().st_uid
    return dict(sha256=sha(path),uid=meta.st_uid,record=json.loads(path.read_text()))


def database(path):
    db = sqlite3.connect('file:'+str(path)+'?mode=ro',uri=True)
    try:
        assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
        versions = [row[0] for row in db.execute('SELECT version FROM schema_migrations ORDER BY version')]
        assert versions == list(range(1,16))
        db.row_factory = sqlite3.Row
        settings = dict(db.execute('SELECT revision,log_level,log_file_bytes,log_files,log_total_bytes,log_retention_seconds FROM settings WHERE id=1').fetchone())
        activation = dict(db.execute('SELECT configured,debug_until FROM b16_log_policy WHERE id=1').fetchone())
        return dict(schema=versions,settings=settings,activation=activation)
    finally:
        db.close()
