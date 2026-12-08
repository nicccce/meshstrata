"""Readonly handoff validation. No compilation, Git, installation or service mutation."""
import hashlib
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
MIHOMO = ROOT / '.local/b16rc-delivery/meshstrata-b16-local-rc1/roles/node/mihomo'
MIHOMO_SHA256 = '19cbe7ba1523a92ed2d0a30716ea093de57db05b7844db23de2b9c21fd7a1afa'


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def free(path):
    value = os.statvfs(path)
    return value.f_bavail * value.f_frsize


def ready(value, frontend=False):
    status = str(value.get('status', '')).lower().replace('-', '_')
    if any(word in status for word in ('not_ready', 'pending', 'building', 'preparing', 'failed', 'blocked')):
        return False
    return value.get('frontend_ready' if frontend else 'backend_ready') is True or (
        status.startswith('ready') or status.endswith('_ready') or value.get('ready') is True
    )


def inspect(root=ROOT):
    api = root / '.local/b16-usage-api.md'
    backend_file = root / '.local/b16-usage-backend-ready.json'
    ui_file = root / '.local/b16-usage-ui-ready.json'
    state = dict(status='waiting_for_ready_artifacts', root_free=free(root), tmp_free=free('/tmp'),
                 mihomo_sha256=sha(MIHOMO), contract_present=api.is_file(),
                 backend_present=backend_file.is_file(), ui_present=ui_file.is_file())
    assert state['mihomo_sha256'] == MIHOMO_SHA256
    backend = json.loads(backend_file.read_text()) if backend_file.exists() else {}
    ui = json.loads(ui_file.read_text()) if ui_file.exists() else {}
    state.update(backend_status=backend.get('status'), ui_status=ui.get('status'),
                 backend_ready=ready(backend), ui_ready=ready(ui, frontend=True))
    if not (api.is_file() and state['backend_ready'] and state['ui_ready']):
        return state, None
    roles = {}
    for name in ('controller', 'agent'):
        item = backend.get('binaries', {}).get(name) or backend.get('roles', {}).get(name) or backend.get(name) or {}
        if isinstance(item, str):
            item = dict(path=item)
        path = item.get('path') or item.get('binary') or backend.get(name + '_binary')
        digest = item.get('sha256') or item.get('binary_sha256') or backend.get(name + '_sha256')
        assert path and digest, 'ready backend lacks executable path or SHA256'
        assert sha(path) == digest, 'ready backend binary changed'
        roles[name] = dict(path=str(Path(path).resolve()), sha256=digest)
    artifact = ui.get('artifacts', ui)
    dist = artifact.get('frontend_dist') or artifact.get('dist_directory') or artifact.get('dist')
    manifest = artifact.get('frontend_manifest') or artifact.get('manifest')
    manifest_sha = artifact.get('frontend_manifest_sha256') or artifact.get('manifest_sha256')
    index_sha = artifact.get('index_html_sha256') or artifact.get('index_sha256')
    assert dist and manifest and manifest_sha and index_sha, 'ready UI lacks compiled artifact pins'
    assert sha(manifest) == manifest_sha
    dist = Path(dist).resolve()
    assets = json.loads(Path(manifest).read_text())
    assert assets['index.html'] == index_sha == sha(dist / 'index.html')
    assert backend['frontend_index_sha256'] == index_sha
    assert backend['frontend_manifest_sha256'] == manifest_sha
    assert sha(backend['frontend_manifest']) == manifest_sha
    if backend.get('contract_sha256'):
        assert backend['contract_sha256'] == sha(api)
    for name, digest in assets.items():
        relative = Path(name)
        assert not relative.is_absolute() and '..' not in relative.parts
        assert sha(dist / relative) == digest, 'compiled asset changed'
    state.update(status='verified_ready_artifacts', roles=roles, index_sha256=index_sha,
                 frontend_manifest_sha256=manifest_sha, api_sha256=sha(api),
                 ui_handoff_sha256=sha(ui_file), backend_handoff_sha256=sha(backend_file))
    inputs = dict(state, dist=str(dist), assets=assets, mihomo=str(MIHOMO),
                  api_file=str(api), backend_file=str(backend_file), ui_file=str(ui_file))
    return state, inputs
