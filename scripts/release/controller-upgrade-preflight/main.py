#!/usr/bin/env python3
"""Read-only, fixed-pair Controller upgrade assessment. Never executes an upgrade."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import subprocess
import sys
import tarfile
import time
from urllib.parse import quote, urlsplit

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
PATH = '/usr/sbin:/usr/bin:/sbin:/bin'
NAME = 'meshstrata-controller'
ETC, STATE, BIN = '/etc/' + NAME, '/var/lib/' + NAME, '/opt/' + NAME
MARKER = '.meshstrata-controller-install'
CONFIG = ETC + '/controller.json'
EXE = BIN + '/' + NAME
WEB_FILES = {'tls_cert_file': 'web-cert.pem', 'tls_key_file': 'web-key.pem', 'web_ca_file': 'web-ca.pem'}


class Refused(Exception):
    def __init__(self, code, **params):
        self.code, self.params = code, params


def need(ok, code, **params):
    if not ok:
        raise Refused(code, **params)


def ancestors(path):
    for parent in Path(path).parents:
        s = parent.lstat()
        need(stat.S_ISDIR(s.st_mode) and not s.st_mode & 0o022 or
             stat.S_ISDIR(s.st_mode) and s.st_uid == 0 and s.st_mode & stat.S_ISVTX,
             'CU_UNSAFE_ANCESTOR', path=str(parent))


def metadata(path, uid=None, gid=None, mode=None, directory=False):
    path = Path(path)
    ancestors(path)
    s = path.lstat()
    need((stat.S_ISDIR if directory else stat.S_ISREG)(s.st_mode), 'CU_UNSAFE_FILE_TYPE', path=str(path))
    need((not s.st_mode & 0o022 or directory and s.st_uid == 0 and s.st_mode & stat.S_ISVTX) and
         (directory or s.st_nlink == 1), 'CU_UNSAFE_FILE', path=str(path))
    need(uid is None or s.st_uid == uid, 'CU_FOREIGN_OWNER', path=str(path))
    need(gid is None or s.st_gid == gid, 'CU_FOREIGN_GROUP', path=str(path))
    need(mode is None or stat.S_IMODE(s.st_mode) == mode, 'CU_WRONG_MODE', path=str(path))
    return s


def stamp(s):
    return (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)


def file_read(path, limit=65536, uid=None, gid=None, mode=None, digest=False):
    path = Path(path)
    before = metadata(path, uid, gid, mode)
    need(before.st_size <= limit, 'CU_FILE_TOO_LARGE', path=str(path))
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    with os.fdopen(fd, 'rb') as stream:
        need(stamp(os.fstat(stream.fileno())) == stamp(before), 'CU_FILE_CHANGED', path=str(path))
        value = hashlib.file_digest(stream, 'sha256').hexdigest() if digest else stream.read(limit + 1)
        need(stamp(os.fstat(stream.fileno())) == stamp(before), 'CU_FILE_CHANGED', path=str(path))
    need(stamp(path.lstat()) == stamp(before), 'CU_FILE_CHANGED', path=str(path))
    return value


def sha(path):
    return file_read(path, 256 << 20, digest=True)


def unique_object(pairs):
    value = {}
    for key, item in pairs:
        need(key not in value, 'CU_DUPLICATE_JSON_FIELD')
        value[key] = item
    return value


def decode(raw):
    try:
        return json.loads(raw, object_pairs_hook=unique_object)
    except (ValueError, UnicodeError):
        raise Refused('CU_INVALID_JSON')


def invoke(args, data=None):
    result = subprocess.run(list(map(str, args)), input=data, stdin=subprocess.DEVNULL if data is None else None,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, env={'PATH': PATH, 'LANG': 'C'}, timeout=10)
    need(result.returncode == 0 and len(result.stdout) <= 65536, 'CU_READ_COMMAND_FAILED', command=Path(str(args[0])).name)
    return result.stdout


def signed(folder, spec):
    folder = Path(folder)
    need(sha(folder / 'review-key.pub') == spec['key_sha256'], 'CU_TRUST_KEY_MISMATCH')
    need(sha(folder / 'SHA256SUMS') == spec['index_sha256'], 'CU_SIGNED_INDEX_MISMATCH')
    file_read(folder / 'SHA256SUMS.sig', 64)
    try:
        invoke(['openssl', 'pkeyutl', '-verify', '-rawin', '-pubin', '-inkey', folder / 'review-key.pub',
                '-in', folder / 'SHA256SUMS', '-sigfile', folder / 'SHA256SUMS.sig'])
    except Refused:
        raise Refused('CU_SIGNATURE_INVALID', package=str(folder))
    verify_index(folder)


def verify_index(folder):
    seen = set()
    rows = file_read(folder / 'SHA256SUMS', 1 << 20).decode().splitlines()
    need(0 < len(rows) <= 4096, 'CU_INDEX_SIZE')
    for row in rows:
        parts = row.split('  ', 1)
        need(len(parts) == 2, 'CU_INVALID_INDEX')
        digest, name = parts
        p = Path(name)
        need(re.fullmatch('[0-9a-f]{64}', digest) and not p.is_absolute() and '..' not in p.parts and
             str(p) == name and name not in seen, 'CU_INVALID_INDEX')
        seen.add(name)
        need(sha(folder / name) == digest, 'CU_PAYLOAD_MISMATCH', file=name)


def verify_source_archive(path, inventory):
    seen, total = set(), 0
    metadata(path)
    with tarfile.open(path, 'r|gz') as archive:
        for member in archive:
            p = Path(member.name)
            total += member.size
            need(total <= 256 << 20 and member.isfile() and not p.is_absolute() and '..' not in p.parts and
                 member.name in inventory and member.name not in seen, 'CU_UNSAFE_SOURCE_ARCHIVE', archive=str(path), member=member.name[:512])
            need(hashlib.file_digest(archive.extractfile(member), 'sha256').hexdigest() == inventory[member.name], 'CU_SOURCE_MEMBER_MISMATCH', archive=str(path), member=member.name[:512])
            seen.add(member.name)
    need(seen == set(inventory), 'CU_INCOMPLETE_SOURCE_ARCHIVE', archive=str(path))


def source_schema(folder, expected, base_inventory=None):
    inventory = decode(file_read(folder / 'source-files.json', 4 << 20))
    need(len(inventory) <= 10000, 'CU_SOURCE_INVENTORY_TOO_LARGE')
    manifest = decode(file_read(folder / 'manifest.json'))
    digest = manifest.get('source_digest', manifest.get('SourceDigest', manifest.get('source_inventory_sha256')))
    need(sha(folder / 'source-files.json') == digest, 'CU_SOURCE_DIGEST_MISMATCH', package=str(folder))
    archive_inventory = inventory
    composite = manifest.get('contract') == 'meshstrata.controller-egress-recovery.delta.v1'
    if composite:
        need(base_inventory is not None and manifest.get('schema_change') is False, 'CU_COMPOSITE_SOURCE_BASE_REQUIRED')
        need(sha(folder / 'frontend-source-files.json') == manifest['frontend_source_inventory_sha256'] and
             sha(folder / 'frontend-manifest.json') == manifest['frontend_manifest_sha256'], 'CU_COMPOSITE_UI_SOURCE_MISMATCH')
        frontend_source = decode(file_read(folder / 'frontend-source-files.json', 4 << 20))
        # This frozen profile intentionally archives its delta plus frontend source,
        # rather than pretending source.tar.gz is another full source checkout.
        delta_name = 'controller/internal/storage/dbgen/i03_gateway.sql.go'
        archive_inventory = dict(frontend_source)
        archive_inventory[delta_name] = manifest['backend_delta_sha256']
        compiled = decode(file_read(folder / 'frontend-manifest.json', 4 << 20))
        verify_source_archive(folder / 'frontend.tar.gz', compiled)
        resolved = dict(base_inventory)
        resolved.update(archive_inventory)
        resolved.update({'controller/internal/webui/dist/' + name: digest for name, digest in compiled.items()})
        need(all(resolved.get(name) == digest for name, digest in inventory.items()), 'CU_COMPOSITE_SOURCE_UNRESOLVED')
    verify_source_archive(folder / 'source.tar.gz', archive_inventory)
    migrations = {name.rsplit('/', 1)[1]: digest for name, digest in inventory.items()
                  if name.startswith('controller/internal/storage/migrations/') and name.endswith('.sql')}
    names = sorted(migrations)
    need(len(names) == expected and all(n.startswith('%03d_' % i) for i, n in enumerate(names, 1)), 'CU_SCHEMA_PROFILE_MISMATCH')
    if expected == 15:
        need(names[-3:] == ['013_b13_node_metadata.sql', '014_b13_location.sql', '015_b16_log_policy.sql'], 'CU_SCHEMA_PROFILE_MISMATCH')
    return migrations


def verify_medium(root, spec):
    root = Path(root).absolute()
    need(sha(root / 'media.sh') == spec['entry_sha256'] and sha(root / 'MEDIA.json') == spec['media_json_sha256'] and
         sha(root / 'SHA256SUMS') == spec['media_index_sha256'], 'CU_MEDIA_PIN_MISMATCH')
    verify_index(root)
    if 'media_key_sha256' in spec:
        signed(root, dict(key_sha256=spec['media_key_sha256'], index_sha256=spec['media_index_sha256']))
    need(decode(file_read(root / 'MEDIA.json'))['profile'] == spec['profile'], 'CU_MEDIA_PROFILE_MISMATCH')
    roles = {name: root / item['path'] for name, item in spec['roles'].items()}
    checked = set()
    for role, folder in roles.items():
        if folder not in checked:
            signed(folder, spec['roles'][role])
            checked.add(folder)
    for role in ['controller', 'service', 'recovery']:
        need(sha(roles[role] / ('meshstrata-' + role)) == spec[role + '_sha256'], 'CU_ROLE_PIN_MISMATCH', role=role)
    service = decode(file_read(roles['service'] / 'manifest.json'))
    need(service['Contract'] == 'meshstrata.controller-egress-service.v1' and service['Profile'] == spec['profile'] and
         service['ProductDigest'] == spec['roles']['node']['index_sha256'] and service['ControllerSHA256'] == spec['controller_sha256'] and
         service['ControllerDeltaSumsSHA256'] == spec['roles']['controller']['index_sha256'] and
         service['RecoverySumsSHA256'] == spec['roles']['recovery']['index_sha256'], 'CU_SERVICE_BINDING_MISMATCH')
    recovery = decode(file_read(roles['recovery'] / 'manifest.json'))
    schemas = recovery.get('supported_database_schemas', [recovery.get('supported_database_schema')])
    need(spec['schema'] in schemas and recovery['tested_input_release_sha256'] == spec['roles']['node']['index_sha256'] and
         recovery['files']['meshstrata-recovery'] == spec['recovery_sha256'], 'CU_RECOVERY_BINDING_MISMATCH')
    migrations = source_schema(roles['node'], spec['schema'])
    if roles['controller'] != roles['node']:
        need(source_schema(roles['controller'], spec['schema'], decode(file_read(roles['node'] / 'source-files.json', 4 << 20))) == migrations, 'CU_CONTROLLER_SCHEMA_MISMATCH')
    return dict(root=root, spec=spec, roles=roles, service=service, recovery=recovery, migrations=migrations)


class Installation:
    def __init__(self, root):
        self.root = Path(root).absolute()
        metadata(self.root, uid=0, directory=True)

    def path(self, logical):
        p = Path(logical)
        need(p.is_absolute() and '..' not in p.parts and str(p) == logical, 'CU_UNSAFE_LOGICAL_PATH')
        return self.root / logical.lstrip('/')

    def read(self, logical, limit=65536, uid=0, gid=0, mode=None):
        return file_read(self.path(logical), limit, uid, gid, mode)

    def platform(self):
        p = self.path('/etc/os-release')
        if p.is_symlink():
            ancestors(p)
            s = p.lstat()
            need(s.st_uid == s.st_gid == 0 and os.readlink(p) in ['../usr/lib/os-release', '/usr/lib/os-release'], 'CU_OS_IDENTITY_LINK_UNTRUSTED')
            raw = self.read('/usr/lib/os-release')
        else:
            raw = self.read('/etc/os-release')
        names = dict(line.split('=', 1) for line in raw.decode().splitlines() if '=' in line)
        identifier = names.get('ID', '').strip('"\'')
        need(identifier in ['ubuntu', 'alpine'], 'CU_PLATFORM_UNSUPPORTED')
        return 'systemd' if identifier == 'ubuntu' else 'openrc'

    def account(self, uid, gid):
        need(type(uid) is int and type(gid) is int and uid > 0 and gid > 0, 'CU_INVALID_ACCOUNT_ID')
        rows = [line.split(':') for line in self.read('/etc/passwd').decode().splitlines()]
        account = [r for r in rows if r[0] == NAME]
        need(len(account) == 1 and len(account[0]) == 7 and account[0][2:4] == [str(uid), str(gid)] and
             account[0][5:] == [STATE, '/sbin/nologin'], 'CU_ACCOUNT_MISMATCH')
        need(not any(len(r) == 7 and r[0] != NAME and r[2] == str(uid) for r in rows), 'CU_ACCOUNT_ALIAS')
        groups = [line.split(':') for line in self.read('/etc/group').decode().splitlines()]
        primary = [r for r in groups if r[0] == NAME]
        need(len(primary) == 1 and len(primary[0]) == 4 and primary[0][2] == str(gid) and
             primary[0][3] in ['', NAME], 'CU_GROUP_MISMATCH')
        need(not any(len(r) == 4 and r[0] != NAME and (r[2] == str(gid) or NAME in r[3].split(',')) for r in groups), 'CU_EXTRA_GROUP_OR_MEMBER')

    def inspect(self, source):
        init = self.platform()
        need(os.path.lexists(self.path(ETC + '/' + MARKER)), 'CU_SOURCE_NOT_MANAGED')
        raw = self.read(ETC + '/' + MARKER, mode=0o600)
        intent = decode(raw)
        need(set(intent) == {'Contract', 'Product', 'Addon', 'Init', 'Policy'} and
             intent['Contract'] == 'meshstrata.controller-install.v1', 'CU_INSTALL_INTENT_INVALID')
        need(intent['Product'] == source['spec']['roles']['node']['index_sha256'] and
             intent['Addon'] == source['spec']['roles']['service']['index_sha256'] and intent['Init'] == init, 'CU_FOREIGN_INSTALL_INTENT')
        need(os.path.lexists(self.path(ETC + '/install-state.json')), 'CU_INSTALL_INCOMPLETE')
        state = decode(self.read(ETC + '/install-state.json', mode=0o600))
        need(state['Contract'] == 'meshstrata.controller-install-state.v1' and state.get('Initialized') is True, 'CU_INSTALL_INCOMPLETE')
        need(not state.get('PendingConfig'), 'CU_PENDING_CONFIGURATION')
        need(not state.get('NodeInstalled') and not state.get('NodeID'), 'CU_BOTH_ROLE_UNSUPPORTED')
        for logical in ['/etc/meshstrata-node', '/opt/meshstrata-node', '/var/lib/meshstrata-node',
                        '/etc/systemd/system/meshstrata-node.service', '/etc/init.d/meshstrata-node']:
            need(not os.path.lexists(self.path(logical)), 'CU_LOCAL_NODE_UNSUPPORTED', path=logical)
        uid, gid = state['UID'], state['GID']
        self.account(uid, gid)
        for logical, mode, owner, group in [(ETC, 0o755, 0, 0), (BIN, 0o755, 0, 0), (STATE, 0o700, uid, gid), (ETC + '/keys', 0o700, uid, gid)]:
            metadata(self.path(logical), owner, group, mode, directory=True)
            need(self.read(logical + '/' + MARKER, uid=owner, gid=group, mode=0o600) == raw, 'CU_DIRECTORY_INTENT_MISMATCH', path=logical)
        metadata(self.path(EXE), 0, 0, 0o755)
        need(sha(self.path(EXE)) == source['spec']['controller_sha256'], 'CU_INSTALLED_BINARY_MISMATCH')
        cfg_raw = self.read(CONFIG, mode=0o644)
        need(hashlib.sha256(cfg_raw).hexdigest() == state['ConfigHash'], 'CU_CONFIG_HASH_MISMATCH')
        cfg = decode(cfg_raw)
        policy, secure = intent['Policy'], cfg['secure']
        need(cfg['state_dir'] == STATE and cfg['listen_address'] == policy['Listen'] and secure['enable_v2'] is True and
             secure['public_origin'] == policy['Origin'] and secure['control_listen_address'] == policy['ControlListen'] and
             secure['controller_url'] == policy['ControlOrigin'] and secure['server_names'] == policy['Names'] and
             secure['allowed_origins'] == [policy['Origin']] and secure['egress_probes'] == policy['Canary'] and
             secure['current_key_id'] == 'service-v1' and secure['bootstrap_file'] == ETC + '/keys/bootstrap.json', 'CU_CONFIG_POLICY_MISMATCH')
        need(secure['key_files'] == {'service-v1': ETC + '/keys/master.key'}, 'CU_MASTER_KEY_REFERENCE_MISMATCH')
        need(set(cfg) == {'state_dir','listen_address','secure','log_level','log_file_bytes','log_files','log_total_bytes','log_retention_seconds'} and
             [cfg[key] for key in ['log_level','log_file_bytes','log_files','log_total_bytes','log_retention_seconds']] ==
             ['warn',5 << 20,4,20 << 20,604800], 'CU_STARTUP_POLICY_MISMATCH')
        self.check_materials(secure, state, raw)
        unit = '/etc/systemd/system/' + NAME + '.service' if init == 'systemd' else '/etc/init.d/' + NAME
        expected = source['roles']['service'] / ('meshstrata-controller.service' if init == 'systemd' else 'meshstrata-controller.openrc')
        actual = self.read(unit, mode=0o644 if init == 'systemd' else 0o755)
        need(hashlib.sha256(actual).hexdigest() == sha(expected), 'CU_SERVICE_TEMPLATE_MISMATCH')
        collisions = ['/etc/conf.d/' + NAME, '/etc/default/' + NAME]
        if init == 'openrc':
            need(not any(self.path('/etc/conf.d').glob(NAME + '.*')), 'CU_SERVICE_OVERRIDE')
        for parent in ['/etc/systemd/system', '/run/systemd/system', '/run/systemd/transient', '/usr/lib/systemd/system', '/lib/systemd/system']:
            collisions.extend([parent + '/' + NAME + '.service', parent + '/' + NAME + '.service.d'])
        collisions += ['/etc/init.d/' + NAME]
        for logical in collisions:
            if logical != unit:
                need(not os.path.lexists(self.path(logical)), 'CU_SERVICE_OVERRIDE', path=logical)
        return dict(init=init, uid=uid, gid=gid, role='effective_controller_only', role_record='B17 intent does not persist requested Role; initialized and no local Node required',
                    config_hash=state['ConfigHash'], material_files=len(state['Materials']), unit=unit, cfg=cfg)

    def check_materials(self, secure, state, intent):
        # renew-web-tls keeps the original master/bootstrap files and records
        # a new, marked directory for each set of Web credentials.
        keys = ETC + '/keys'
        active = str(Path(secure['tls_cert_file']).parent)
        need(all(secure[field] == active + '/' + leaf for field, leaf in WEB_FILES.items()),
             'CU_MATERIAL_PATH_MISMATCH')
        materials = state.get('Materials')
        need(isinstance(materials, dict), 'CU_MATERIAL_HASH_MISMATCH')
        dirs = {str(Path(name).parent) for name in materials} | {keys, active}
        required = {keys + '/' + name for name in ('master.key', 'bootstrap.json', 'bootstrap-proof')}
        uid, gid = state['UID'], state['GID']
        for directory in dirs:
            if directory != keys:
                need(re.fullmatch(ETC + '/web-[0-9a-f]{16}', directory), 'CU_MATERIAL_PATH_MISMATCH')
                metadata(self.path(directory), uid, gid, 0o700, directory=True)
                need(self.read(directory + '/' + MARKER, uid=uid, gid=gid, mode=0o600) == intent,
                     'CU_DIRECTORY_INTENT_MISMATCH')
            required.update(directory + '/' + leaf for leaf in WEB_FILES.values())
        need(set(materials) == required, 'CU_MATERIAL_PATH_MISMATCH')
        web = {}
        for logical, digest in materials.items():
            data = self.read(logical, 1 << 20, uid, gid, 0o600)
            need(digest == hashlib.sha256(data).hexdigest(), 'CU_MATERIAL_HASH_MISMATCH')
            if logical.startswith(active + '/web-'):
                web[Path(logical).name] = data
        self.check_tls(secure, web)

    def check_tls(self, secure, web):
        cert = web['web-cert.pem']
        invoke(['openssl', 'x509', '-noout', '-checkend', '0'], cert)
        host = urlsplit(secure['public_origin']).hostname
        need(bool(host), 'CU_TLS_ORIGIN_INVALID')
        import ipaddress
        try:
            ipaddress.ip_address(host)
            flag = '-verify_ip'
        except ValueError:
            flag = '-verify_hostname'
        # Verify only against the approved CA. Imported PEM bundles may include
        # intermediates after the leaf, just as in the original service installer.
        chain = self.path(secure['tls_cert_file'])
        ca = self.path(secure['web_ca_file'])
        invoke(['openssl', 'verify', '-trusted', ca, '-untrusted', chain, '-purpose', 'sslserver', flag, host], cert)
        need(self.read(secure['tls_cert_file'], 1 << 20, uid=None, gid=None) == cert and
             self.read(secure['web_ca_file'], 1 << 20, uid=None, gid=None) == web['web-ca.pem'], 'CU_FILE_CHANGED')
        pub = invoke(['openssl', 'x509', '-pubkey', '-noout'], cert)
        cert_pub = invoke(['openssl', 'pkey', '-pubin', '-outform', 'DER'], pub)
        key_pub = invoke(['openssl', 'pkey', '-pubout', '-outform', 'DER'], web['web-key.pem'])
        need(cert_pub == key_pub, 'CU_TLS_KEY_MISMATCH')

    def database(self, installed):
        path = self.path(STATE + '/controller.db')
        before = metadata(path, installed['uid'], installed['gid'], 0o600)
        wal = self.path(STATE + '/controller.db-wal')
        for suffix in ['-wal', '-shm']:
            sidecar = Path(str(path) + suffix)
            if os.path.lexists(sidecar):
                metadata(sidecar, installed['uid'], installed['gid'])
        if wal.exists() and wal.stat().st_size:
            return dict(schema=None, main_bytes=before.st_size, wal_bytes=wal.stat().st_size,
                        consistency='not_read: committed WAL requires later locked cold B18 snapshot', cold_validation_required=True)
        # immutable=1 is used ONLY with no nonempty WAL. It cannot create SHM,
        # checkpoint, journal or migrate. This is an observation, not a cold backup.
        db = sqlite3.connect('file:' + quote(str(path), safe='/') + '?mode=ro&immutable=1', uri=True, timeout=1)
        deadline = time.monotonic() + 5
        db.set_progress_handler(lambda: int(time.monotonic() > deadline), 1000)
        try:
            db.execute('PRAGMA query_only=ON')
            db.execute('PRAGMA temp_store=MEMORY')
            db.execute('BEGIN')
            need(db.execute('PRAGMA quick_check').fetchone() == ('ok',), 'CU_DATABASE_CORRUPT')
            versions = [row[0] for row in db.execute('SELECT version FROM schema_migrations ORDER BY version LIMIT 17')]
            need(versions == list(range(1, 13)), 'CU_SOURCE_DATABASE_SCHEMA_UNSUPPORTED', observed_versions=versions)
            need(db.execute('PRAGMA foreign_key_check').fetchone() is None, 'CU_DATABASE_FOREIGN_KEY_FAILURE')
        finally:
            db.close()
        need(stamp(path.lstat()) == stamp(before) and (not wal.exists() or wal.stat().st_size == 0), 'CU_DATABASE_CHANGED_DURING_CHECK')
        return dict(schema=12, main_bytes=before.st_size, wal_bytes=0, consistency='observed only; no WAL ignored, no cold consistency claim', cold_validation_required=True)

    def openrc_started(self):
        # Calling rc-service status would also execute administrator shell hooks.
        link = self.path('/run/openrc/started/' + NAME)
        ancestors(link)
        meta = link.lstat()
        need(stat.S_ISLNK(meta.st_mode) and meta.st_uid == meta.st_gid == 0 and
             os.readlink(link) == '/etc/init.d/' + NAME, 'CU_OPENRC_STATE_MISMATCH')
        for state in ('starting', 'stopping', 'inactive', 'failed', 'crashed'):
            need(not os.path.lexists(self.path('/run/openrc/' + state + '/' + NAME)),
                 'CU_SOURCE_SERVICE_NOT_RUNNING')

    def runtime(self, installed):
        if self.root != Path('/'):
            return dict(verified=False, reason='offline root: loaded init state, /proc executable and HTTPS not observed')
        if installed['init'] == 'systemd':
            raw = invoke(['systemctl', 'show', NAME + '.service', '--no-pager',
                '--property=FragmentPath,DropInPaths,ActiveState,SubState,MainPID,User,Group,ExecStart']).decode()
            values = dict(line.split('=', 1) for line in raw.splitlines() if '=' in line)
            need(values['FragmentPath'] == installed['unit'] and not values['DropInPaths'] and values['User'] == values['Group'] == NAME,
                 'CU_LOADED_SERVICE_MISMATCH')
            need(values['ActiveState'] == 'active' and values['SubState'] == 'running', 'CU_SOURCE_SERVICE_NOT_RUNNING')
            need(EXE + ' run -config ' + CONFIG in values['ExecStart'], 'CU_LOADED_COMMAND_MISMATCH')
            pid = int(values['MainPID'])
        else:
            self.openrc_started()
            candidates = []
            for proc in Path('/proc').glob('[0-9]*'):
                try:
                    if (proc / 'cmdline').read_bytes().split(b'\0')[:-1] == [x.encode() for x in [EXE, 'run', '-config', CONFIG]]:
                        candidates.append(int(proc.name))
                except (OSError, ProcessLookupError):
                    pass
            need(len(candidates) == 1, 'CU_OPENRC_CHILD_AMBIGUOUS')
            pid = candidates[0]
            status = (Path('/proc') / str(pid) / 'status').read_text()
            parent = int(next(line.split()[1] for line in status.splitlines() if line.startswith('PPid:')))
            parent_args = (Path('/proc') / str(parent) / 'cmdline').read_bytes().split(b'\0')[:-1]
            parent_proc = Path('/proc') / str(parent)
            parent_uid = next(line.split()[1:] for line in (parent_proc / 'status').read_text().splitlines() if line.startswith('Uid:'))
            need(parent_args and Path(os.fsdecode(parent_args[0])).name == 'supervise-daemon' and NAME.encode() in parent_args and
                 all(int(x) == 0 for x in parent_uid) and
                 os.readlink(parent_proc / 'exe') == os.path.realpath('/sbin/supervise-daemon'), 'CU_OPENRC_SUPERVISOR_MISMATCH')
            record = int(self.read('/run/' + NAME + '.pid', limit=32).strip())
            need(record in [pid, parent], 'CU_OPENRC_PID_RECORD_MISMATCH')
            self.openrc_started()
        need(pid > 1, 'CU_SOURCE_PID_INVALID')
        proc = Path('/proc') / str(pid)
        first = (proc / 'stat').read_bytes()
        need(os.readlink(proc / 'exe') == EXE, 'CU_RUNTIME_EXECUTABLE_PATH_MISMATCH')
        with (proc / 'exe').open('rb') as stream:
            actual = hashlib.file_digest(stream, 'sha256').hexdigest()
        need(actual == sha(self.path(EXE)), 'CU_RUNTIME_BINARY_MISMATCH')
        need((proc / 'cmdline').read_bytes().split(b'\0')[:-1] == [x.encode() for x in [EXE, 'run', '-config', CONFIG]], 'CU_RUNTIME_ARGS_MISMATCH')
        uid = next(line.split()[1:] for line in (proc / 'status').read_text().splitlines() if line.startswith('Uid:'))
        need(all(int(x) == installed['uid'] for x in uid), 'CU_RUNTIME_UID_MISMATCH')
        need(first.split(b') ', 1)[1].split()[19] == (proc / 'stat').read_bytes().split(b') ', 1)[1].split()[19], 'CU_RUNTIME_PID_CHANGED')
        return dict(verified=True, init=installed['init'], pid=pid, binary_sha256=actual, https='not_requested; runtime ownership is not HTTPS readiness')


def disk_budget(installation, installed, database, source, target, work_dir, backup_parent, scratch_dir):
    work = installation.path(work_dir)
    need(not os.path.lexists(work), 'CU_WORK_ALREADY_EXISTS')
    backup = installation.path(backup_parent)
    scratch = installation.path(scratch_dir)
    state = installation.path(STATE)
    legacy_tmp = installation.path('/tmp')
    for path in (work.parent, backup, scratch, state, legacy_tmp):
        metadata(path, directory=True)
    # Conservative preparation estimate, not a claim of SQLite migration RTO/size.
    db = database['main_bytes'] + database['wal_bytes']
    materials = sum(installation.path(p).stat().st_size for p in installed['cfg']['secure']['key_files'].values()) + (2 << 20)
    content = db + materials
    switch = sum((target['roles'][role] / ('meshstrata-' + role)).stat().st_size for role in ['controller', 'service']) + installation.path(EXE).stat().st_size + (8 << 20)
    # The old service wrapper stages all three executables under /tmp and
    # launches Recovery without TMPDIR, regardless of the planned scratch path.
    legacy_tools = sum((source['roles'][role] / ('meshstrata-' + role)).stat().st_size
                       for role in ('controller', 'recovery', 'service'))
    demands = [('staging_and_old_program', work.parent, switch),
               ('encrypted_backup_and_verified_empty_restore', backup, content * 3 + (16 << 20)),
               ('original_profile_tools_and_snapshot', legacy_tmp, legacy_tools + content * 3 + (32 << 20)),
               ('migration_copy_scratch', scratch, content),
               ('database_migration_reserve', state, db * 2 + (32 << 20))]
    groups = {}
    for label, path, size in demands:
        device = str(path.stat().st_dev)
        v = os.statvfs(path)
        item = groups.setdefault(device, dict(device=device, available_bytes=v.f_bavail * v.f_frsize, required_bytes=0, demands=[]))
        item['required_bytes'] += size
        item['demands'].append(dict(purpose=label, bytes=size))
    return dict(estimate_only=True, cold_content_bytes=content, devices=list(groups.values()),
                enough=all(item['available_bytes'] >= item['required_bytes'] for item in groups.values()),
                caveat='Recompute under maintenance lock from a validated cold snapshot; do not ignore WAL or substitute free space on another device.')


def assessment(args):
    pins = decode(file_read(HERE / 'profiles.json', 1 << 20))
    result = dict(contract='meshstrata.controller-upgrade-preflight.v1', status='blocked', upgrade_allowed=False, read_only=True,
                  scope='controller-only; fixed development pair; no actual upgrade or rollback implementation', checks=[], blockers=[],
                  writes_performed=False, source_profile=pins['source']['profile'], target_profile=pins['target']['profile'])
    def block(code, **params):
        result['blockers'].append(dict(code=code, **params))
    try:
        source = verify_medium(args.source_media, pins['source'])
        result['checks'].append(dict(check='source_media_signatures_and_composite_source', status='verified'))
        target = verify_medium(args.target_media, pins['target'])
        result['checks'].append(dict(check='target_media_signatures_and_full_source', status='verified'))
        need(all(target['migrations'].get(n) == h for n, h in source['migrations'].items()), 'CU_MIGRATION_PREFIX_CHANGED')
        result['checks'].append(dict(check='media_signatures_role_bindings_and_exact_migration_prefix', status='verified'))
        result['versions'] = dict(source_schema=12, target_schema=15, source_controller=pins['source']['controller_sha256'], target_controller=pins['target']['controller_sha256'],
            source_node_index=pins['source']['roles']['node']['index_sha256'], target_node_index=pins['target']['roles']['node']['index_sha256'])
        block('CU_UPGRADE_TRANSACTION_MISSING', reason='Target installer is a fresh-install profile; original Product/Addon ownership cannot be replaced or adopted by that installer.')
        block('CU_SCHEMA_ROLLBACK_UNSUPPORTED', reason='New startup migrates 12 to15. Old Controller rejects15; neither Recovery nor the service adapter supplies a lossless schema downgrade or versioned Controller switch transaction.')
        block('CU_RESTORED_SERVICE_ADOPTION_UNSUPPORTED', reason='B18 provides an exact-version encrypted empty-target data image, not the original service approval marker or an authorized restored-service activation transaction.')
        result['rollback_boundary'] = dict(old_binary_on_schema15='refused', new_archive_with_old_profile='refused', old_snapshot='only restores its own point in time; later writes/revocations absent',
            required='Fence all Controller writes and remote approvals/revocations until commit, validate original-profile cold backup+empty restore before migration, and deliver signed ownership transition with durable journal/resume/rollback. After new writes, require an explicit supported reverse migration/replay design or forward repair; never silently restore old snapshot.')
        result['cold_backup'] = dict(required_before_switch=True, currently_executed=False, preserve=['SQLite committed WAL-consistent state', 'all current/historical master keys and exact config', 'management TLS/CA and Controller control-plane identity state', 'exact old and new signed package/profile, UID/GID, service templates and original ownership evidence'],
            source_command=['sh', str(Path(args.source_media).absolute() / 'media.sh'), 'svc', 'backup', '--key-file', '/SEPARATE-PRIVATE/recovery.key', '--output', '/PRIVATE-BACKUPS/controller-old.msb', '--ack-services-stopped'],
            note='Future maintenance step only. Stop only owned Controller, hold operation/process locks, generate separate recovery secret; verify an empty-target restore with the original composite Controller profile. Do not run these commands as part of preflight.')
        if args.packages_only:
            block('CU_INSTALLATION_NOT_INSPECTED', reason='packages-only does not prove installed role or available storage')
            return result
        need(os.geteuid() == 0, 'CU_ROOT_REQUIRED_FOR_PRIVATE_INSTALLATION_INSPECTION')
        installation = Installation(args.root)
        installed = installation.inspect(source)
        result['installation'] = {k: v for k, v in installed.items() if k != 'cfg'}
        result['checks'].append(dict(check='original_account_intent_config_material_and_service_ownership', status='verified'))
        try:
            runtime = installation.runtime(installed)
            result['runtime'] = runtime
            if not runtime['verified']:
                block('CU_LIVE_RUNTIME_NOT_OBSERVED', reason=runtime['reason'])
        except (Refused, OSError, subprocess.TimeoutExpired) as error:
            block(error.code if isinstance(error, Refused) else 'CU_RUNTIME_INSPECTION_UNAVAILABLE')
        database = installation.database(installed)
        result['database'] = database
        if database['schema'] is None:
            block('CU_WAL_COLD_VALIDATION_REQUIRED', reason=database['consistency'])
        result['disk'] = disk_budget(installation, installed, database, source, target, args.work_dir, args.backup_parent, args.scratch_dir)
        if not result['disk']['enough']:
            block('CU_INSUFFICIENT_DISK', reason='device-merged staging/backup/scratch/migration estimate does not fit')
    except Refused as error:
        block(error.code, **error.params)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, sqlite3.Error, tarfile.TarError, subprocess.TimeoutExpired):
        block('CU_INPUT_OR_READ_FAILED', reason='unsafe/missing/incomplete input; no mutation attempted')
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-media', type=Path, required=True)
    parser.add_argument('--target-media', type=Path, required=True)
    parser.add_argument('--root', type=Path, default=Path('/'), help='inspection root; an offline root never proves live service state')
    parser.add_argument('--work-dir', default='/var/lib/meshstrata-controller-upgrade', help='prospective nonexistent logical target path; never created')
    parser.add_argument('--backup-parent', default='/var/lib', help='existing logical path for future encrypted backup/empty restore')
    parser.add_argument('--scratch-dir', default='/tmp', help='future migration copy directory; original recovery also needs /tmp')
    parser.add_argument('--packages-only', action='store_true', help='verify fixed media/rollback limits without inspecting an installation')
    args = parser.parse_args()
    result = assessment(args)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2))
    return 0 if result['upgrade_allowed'] else 3


if __name__ == '__main__':
    raise SystemExit(main())
