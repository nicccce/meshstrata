"""Verify only ready same-batch artifacts; never build or start services."""
import hashlib
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
FILES = {name: ROOT / ('.local/b16-log-policy-' + suffix) for name, suffix in (
    ('api', 'api.md'), ('backend', 'backend-ready.json'), ('ui', 'ui-ready.json'))}


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def capacity():
    free = {}
    for name, path in [('root', ROOT), ('tmp', Path('/tmp'))]:
        value = os.statvfs(path)
        free[name] = value.f_bavail * value.f_frsize
    memory = {}
    for line in Path('/proc/meminfo').read_text().splitlines():
        key, value = line.split(':', 1)
        if key in ('MemAvailable', 'SwapFree'):
            memory[key] = int(value.split()[0]) * 1024
    return dict(free_bytes=free, **memory)


def ready(value):
    status = str(value.get('status', '')).lower().replace('-', '_')
    if any(word in status for word in ('pending', 'not_ready', 'preparing', 'building', 'blocked', 'failed')):
        return False
    return status.startswith('ready') or status == 'frontend_ready_for_backend_embed_and_combined_qa' or status.endswith('_ready') or value.get('frontend_ready') is True


def inspect(allow_built_candidate=False):
    state = dict(status='waiting_for_contract_and_ready_artifacts', **capacity(),
                 present={key: path.is_file() for key, path in FILES.items()})
    if not all(state['present'].values()):
        return state, None
    backend, ui = [json.loads(FILES[key].read_text()) for key in ('backend', 'ui')]
    state.update(backend_status=backend.get('status'), ui_status=ui.get('status'))
    explicitly_built = (allow_built_candidate and
        FILES['backend'].name == 'b16-log-policy-final-ready.json' and
        backend.get('status') == 'built_final_smoke_pending' and bool(backend.get('binaries')))
    if not ((ready(backend) or explicitly_built) and ready(ui)):
        return state, None
    roles = {}
    for role in ('controller', 'agent'):
        item = backend.get('binaries', {}).get(role) or backend.get('roles', {}).get(role)
        assert isinstance(item, dict), 'ready backend must pin both executables'
        path, digest = item.get('path') or item.get('binary'), item.get('sha256')
        assert path and digest and sha(path) == digest, 'role artifact changed'
        roles[role] = dict(path=str(Path(path).resolve()), sha256=digest)
    artifact = ui.get('artifacts', ui)
    dist = Path(artifact.get('frontend_dist') or artifact.get('dist')).resolve()
    manifest = artifact.get('frontend_manifest') or artifact.get('manifest')
    manifest_sha = artifact.get('frontend_manifest_sha256') or artifact.get('manifest_sha256')
    index_sha = artifact.get('index_html_sha256') or artifact.get('index_sha256')
    assert manifest and manifest_sha and index_sha
    assert sha(manifest) == manifest_sha
    assets = {}
    for row in Path(manifest).read_text().splitlines():
        digest, name = row.split('  ', 1)
        assert name not in assets
        assets[name] = digest
    assert set(assets) == {p.relative_to(dist).as_posix() for p in dist.rglob('*') if p.is_file()}
    assert assets['index.html'] == index_sha == sha(dist / 'index.html')
    for name, digest in assets.items():
        path = Path(name)
        assert not path.is_absolute() and '..' not in path.parts
        assert sha(dist / path) == digest, 'compiled asset changed'
    # A ready backend must identify the exact frontend it was combined with.
    assert backend['frontend_index_sha256'] == index_sha
    backend_manifest = backend['frontend_manifest']
    backend_manifest_sha = backend['frontend_manifest_sha256']
    assert sha(backend_manifest) == backend_manifest_sha
    assert json.loads(Path(backend_manifest).read_text()) == assets
    if backend.get('contract_sha256'):
        assert sha(FILES['api']) == backend['contract_sha256']
    state.update(status='verified_ready_artifacts', roles=roles, index_sha256=index_sha,
                 final_candidate=FILES['backend'].name == 'b16-log-policy-final-ready.json',
                 built_candidate_explicitly_accepted=explicitly_built,
                 frontend_manifest_sha256=manifest_sha,
                 backend_frontend_manifest_sha256=backend_manifest_sha,
                 matched_manifest_files=len(assets),
                 handoffs={key: sha(path) for key, path in FILES.items()})
    inputs = dict(state, assets=assets, dist=str(dist), files={k: str(v) for k, v in FILES.items()})
    return state, inputs
