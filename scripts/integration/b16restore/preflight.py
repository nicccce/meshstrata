"""Read-only schema15 recovery QA inputs; never build or manufacture a release."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tarfile

ROOT = Path(__file__).resolve().parents[3]

# The acceptance runner uses assertions to validate inputs and outcomes.
if not __debug__:
    raise RuntimeError('Recovery acceptance requires Python assertions')


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def capacity():
    result = {}
    for name, path in [('root', ROOT), ('tmp', Path('/tmp')), ('ram', Path('/dev/shm'))]:
        value = os.statvfs(path)
        result[name] = value.f_bavail * value.f_frsize
    return result


def signed_index(item, required):
    directory, key = Path(item['directory']).resolve(), Path(item['trust_key']).resolve()
    assert sha(key) == item['trust_key_sha256']
    assert sha(directory / 'SHA256SUMS') == item['sha256sums_sha256']
    result = subprocess.run(['openssl', 'pkeyutl', '-verify', '-rawin', '-pubin', '-inkey', str(key),
        '-in', str(directory / 'SHA256SUMS'), '-sigfile', str(directory / 'SHA256SUMS.sig')],
        capture_output=True, timeout=10)
    assert result.returncode == 0, 'signed profile/tool index rejected'
    names = set()
    for row in (directory / 'SHA256SUMS').read_text().splitlines():
        digest, name = row.split('  ', 1)
        path = Path(name)
        assert not path.is_absolute() and '..' not in path.parts and name not in names
        assert re.fullmatch('[0-9a-f]{64}', digest)
        assert sha(directory / name) == digest
        names.add(name)
    assert not (required - names), 'required payload missing from signed index'
    return directory


def recovery_package(item, role, release_digest):
    directory = signed_index(item, {'manifest.json', 'meshstrata-recovery', 'source-files.json', 'source.tar.gz'})
    assert sha(directory / 'manifest.json') == item['manifest_sha256']
    manifest = json.loads((directory / 'manifest.json').read_text())
    assert manifest['contract'] == 'meshstrata.recovery-tool.v1'
    assert manifest['supported_database_schemas'] == [12, 15]
    assert manifest['tested_input_release_sha256'] == release_digest
    assert sha(directory / 'meshstrata-recovery') == manifest['files']['meshstrata-recovery'] == role['sha256']
    inventory = json.loads((directory / 'source-files.json').read_text())
    assert sha(directory / 'source-files.json') == manifest['source_digest']
    names = set()
    with tarfile.open(directory / 'source.tar.gz', mode='r|*') as archive:
        for member in archive:
            assert member.isfile() and member.name in inventory and member.name not in names
            path = Path(member.name)
            assert not path.is_absolute() and '..' not in path.parts
            assert hashlib.file_digest(archive.extractfile(member), 'sha256').hexdigest() == inventory[member.name]
            names.add(member.name)
    assert names == set(inventory)
    return dict(tool_index_sha256=item['sha256sums_sha256'], manifest_sha256=item['manifest_sha256'],
                source_digest=manifest['source_digest'], source_files=len(names))


def package(item, schema):
    directory = signed_index(item, {'manifest.json', 'meshstrata-agent', 'meshstrata-controller', 'source-files.json', 'source.tar.gz'})
    key = Path(item['trust_key']).resolve()
    inventory = json.loads((directory / 'source-files.json').read_text())
    archived = set()
    expanded = 0
    with tarfile.open(directory / 'source.tar.gz', mode='r|*') as archive:
        for member in archive:
            path = Path(member.name)
            assert member.isfile() and not path.is_absolute() and '..' not in path.parts
            assert member.name in inventory and member.name not in archived
            expanded += member.size
            assert expanded <= 256 << 20, 'source archive exceeds QA verification budget'
            source = archive.extractfile(member)
            assert hashlib.file_digest(source, 'sha256').hexdigest() == inventory[member.name]
            archived.add(member.name)
    assert archived == set(inventory), 'signed source archive/inventory mismatch'
    migrations = sorted(Path(name).name for name in inventory
        if name.startswith('controller/internal/storage/migrations/') and name.endswith('.sql'))
    assert len(migrations) == schema
    assert all(name.startswith('%03d_' % number) for number, name in enumerate(migrations, 1))
    if schema == 15:
        assert migrations[-3:] == ['013_b13_node_metadata.sql', '014_b13_location.sql', '015_b16_log_policy.sql']
    return dict(directory=str(directory), trust_key=str(key),
                trust_key_sha256=item['trust_key_sha256'], sha256sums_sha256=item['sha256sums_sha256'], schema=schema)


def inspect(handoff):
    state = dict(status='waiting_for_recovery_handoff', capacity_bytes=capacity(), present=handoff.exists())
    if not handoff.exists():
        return state, None
    data = json.loads(handoff.read_text())
    status = str(data.get('status', '')).lower()
    state['handoff_status'] = status
    if not status.startswith('ready') or any(word in status for word in ('pending', 'not_ready', 'building')):
        return state, None
    roles = {}
    for role in ('controller', 'agent', 'recovery'):
        item = data['roles'][role]
        assert sha(item['path']) == item['sha256'], 'role bytes changed'
        roles[role] = dict(path=str(Path(item['path']).resolve()), sha256=item['sha256'])
    release15 = package(data['release15'], 15)
    for role in ('controller', 'agent'):
        assert sha(Path(release15['directory']) / ('meshstrata-' + role)) == roles[role]['sha256']
    release12 = package(data['release12'], 12) if data.get('release12') else None
    tool_proof = recovery_package(data['recovery_package'], roles['recovery'], release15['sha256sums_sha256'])
    profile_item = dict(directory=str(Path(data['profile']['path']).parent),
        trust_key=release15['trust_key'], trust_key_sha256=release15['trust_key_sha256'],
        sha256sums_sha256=data['profile']['sha256sums_sha256'])
    signed_index(profile_item, {Path(data['profile']['path']).name})
    assert sha(data['profile']['path']) == data['profile']['sha256']
    profile = json.loads(Path(data['profile']['path']).read_text())
    assert profile['production_trust'] is False and profile['release_schema'] == 15
    assert profile['node_index_sha256'] == release15['sha256sums_sha256']
    assert profile['recovery_index_sha256'] == tool_proof['tool_index_sha256']
    assert all(profile['roles'][role]['sha256'] == item['sha256'] for role, item in roles.items())
    assert sha(data['public_role_fingerprints']['path']) == data['public_role_fingerprints']['sha256']
    state.update(status='verified_recovery_QA_inputs', roles=roles,
        release15=release15, release12=release12, handoff_sha256=sha(handoff),
        recovery_package=tool_proof, profile_sha256=data['profile']['sha256'],
        local_trust_scope='independently accepted for this isolated recovery QA only; never production',
        evidence_level=data['evidence_level'])
    return state, dict(state, handoff_file=str(handoff.resolve()), source_handoff=data)
