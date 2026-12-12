"""Independent read-only verification of the exact handed-off medium."""
import importlib.util
import json
from pathlib import Path
import subprocess

from environment import ROOT, sha


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def check():
    handoff = ROOT / '.local/b16-schema15-media-ready.json'
    data = json.loads(handoff.read_text())
    assert data['status'] in (
        'candidate_frozen_producer_checks_pending_independent_install_and_recovery',
        'ready_for_independent_clean_first_install_development_QA')
    medium = Path(data['directory'])
    assert sha(data['archive']) == data['archive_sha256']
    assert sha(medium / 'media.sh') == data['entry_sha256']
    assert sha(medium / 'MEDIA.json') == data['media_json_sha256']
    assert sha(medium / 'review-key.pub') == data['public_key_file_sha256']
    verifier = load('b16platform_recovery_inputs', ROOT / 'scripts/integration/b16restore/preflight.py')
    state, recovery = verifier.inspect(Path(data['matching_recovery_handoff']))
    assert recovery is not None
    verifier.signed_index(dict(directory=str(medium), trust_key=str(medium/'review-key.pub'),
        trust_key_sha256=data['public_key_file_sha256'], sha256sums_sha256=data['signed_index_sha256']),
        {'media.sh', 'MEDIA.json', 'public-role-fingerprints.json'})
    service = medium / 'roles/service'
    verifier.signed_index(dict(directory=str(service), trust_key=str(service/'review-key.pub'),
        trust_key_sha256=data['public_key_file_sha256'], sha256sums_sha256=data['service']['index_sha256']),
        {'controller-service.sh', 'meshstrata-service', 'manifest.json'})
    assert sha(service/'controller-service.sh') == data['service']['bootstrap_sha256']
    assert sha(service/'meshstrata-service') == data['service']['sha256']
    manifest = json.loads((medium/'MEDIA.json').read_text())
    assert manifest == data['ui'] and manifest['release_schema'] == 15
    assert manifest['node_index_sha256'] == state['release15']['sha256sums_sha256']
    for role, item in manifest['roles'].items():
        assert sha(medium/item['path']) == item['sha256']
    assets_file = medium/'ui/frontend-manifest.json'
    assert sha(assets_file) == manifest['frontend_manifest_sha256']
    assets = json.loads(assets_file.read_text())
    for name, digest in assets.items():
        assert not Path(name).is_absolute() and '..' not in Path(name).parts
        assert sha(medium/'ui/frontend'/name) == digest
    assert assets['index.html'] == manifest['frontend_index_sha256']
    result = subprocess.run(['sh', str(medium/'media.sh'), 'verify'], capture_output=True, timeout=90)
    assert result.returncode == 0, 'formal host read-only verify refused'
    return dict(status='verified_new_signed_development_medium', directory=str(medium),
        handoff_sha256=sha(handoff), entry_sha256=data['entry_sha256'], archive_sha256=data['archive_sha256'],
        public_key_sha256=data['public_key_file_sha256'], signed_index_sha256=data['signed_index_sha256'],
        node_index_sha256=data['node_index_sha256'], recovery_index_sha256=data['recovery_index_sha256'],
        service_index_sha256=data['service']['index_sha256'], roles=manifest['roles'], assets=assets,
        asset_count=len(assets), index_sha256=assets['index.html'], release_schema=15,
        templates={name:sha(service/name) for name in ('meshstrata-controller.service','meshstrata-controller.openrc')},
        development_trust='independently accepted authenticated handoff pins for this isolated QA only; not production',
        host_formal_verify_exit=result.returncode)


if __name__ == '__main__':
    print(json.dumps(check(), indent=2))
