#!/usr/bin/env python3
"""Independently verify the supplied observe-fix delta before starting any instance."""
import argparse
import hashlib
import json
import pathlib
import re
import stat
import subprocess
import tarfile

ROOT = pathlib.Path(__file__).resolve().parents[3]


def sha(path):
    with pathlib.Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def regular(path):
    assert stat.S_ISREG(path.lstat().st_mode), 'candidate must contain ordinary files'
    return path


def check(handoff_path, require_ready=True):
    handoff = json.loads(pathlib.Path(handoff_path).read_text())
    if require_ready and handoff['status'] != 'ready_for_QA':
        return dict(status='waiting_for_ready_handoff', stage=handoff.get('stage'))

    item = handoff['controller']
    directory = pathlib.Path(item['directory']).resolve()
    pins = json.loads(pathlib.Path(__file__).with_name('approved-pins.json').read_text())
    key = regular(directory / 'review-key.pub')
    # This key was independently approved before this candidate existed.
    assert sha(key) == item['public_key_sha256'] == pins['keys']['controller']
    archive = regular(pathlib.Path(item['archive']))
    assert sha(archive) == item['archive_sha256']
    sums = regular(directory / 'SHA256SUMS')
    assert sha(sums) == item['signed_index_sha256']

    from cryptography.hazmat.primitives.serialization import load_pem_public_key
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    public = load_pem_public_key(key.read_bytes())
    assert isinstance(public, Ed25519PublicKey)
    public.verify(regular(directory / 'SHA256SUMS.sig').read_bytes(), sums.read_bytes())

    signed = {}
    for line in sums.read_text().splitlines():
        digest, name = line.split('  ', 1)
        assert re.fullmatch(r'[0-9a-f]{64}', digest)
        relative = pathlib.PurePosixPath(name)
        assert not relative.is_absolute() and '..' not in relative.parts
        assert str(relative) == name and name not in signed
        path = regular(directory / name)
        assert path.resolve().is_relative_to(directory)
        assert sha(path) == digest
        signed[name] = digest

    manifest = json.loads((directory / 'manifest.json').read_text())
    assert signed['manifest.json'] == item['manifest_sha256']
    assert signed['meshstrata-controller'] == item['controller_sha256'] == manifest['controller_sha256']
    assert item['controller_sha256'] != pins['original']['controller']
    assert manifest['backend_base_controller_sha256'] == pins['original']['controller']
    assert manifest['base_archive_sha256'] == pins['archives']['b16']
    assert signed['frontend-manifest.json'] == item['frontend_manifest_sha256']
    assert manifest['frontend_manifest_sha256'] == item['frontend_manifest_sha256']
    assert manifest['frontend_index_sha256'] == item['frontend_index_sha256']
    assert manifest['version'] == item['version'] and manifest['build_commit'] == item['build_commit']
    assets = json.loads((directory / 'frontend-manifest.json').read_text())
    assert assets['index.html'] == item['frontend_index_sha256']
    # Read the signed frontend archive in place; never expand a second dist tree.
    actual = {}
    with tarfile.open(directory / 'frontend.tar.gz', 'r:gz') as bundle:
        for entry in bundle:
            assert entry.isdir() or entry.isfile(), 'unexpected frontend archive member type'
            if entry.isdir():
                continue
            name = entry.name.removeprefix('./')
            if name.startswith('dist/'):
                name = name[5:]
            assert name in assets and name not in actual
            with bundle.extractfile(entry) as stream:
                actual[name] = hashlib.file_digest(stream, 'sha256').hexdigest()
    assert actual == assets, 'signed frontend archive differs from approved asset inventory'
    media_proof = {}
    if require_ready:
        medium = handoff['media']
        media = pathlib.Path(medium['directory']).resolve()
        assert sha(regular(media / 'media.sh')) == medium['entry_sha256']
        assert sha(regular(media / 'SHA256SUMS')) == medium['checksums_sha256']
        assert sha(regular(media / 'MEDIA.json')) == medium['media_json_sha256']
        metadata = json.loads((media / 'MEDIA.json').read_text())
        assert metadata['profile'] == handoff['profile']
        role = pathlib.PurePosixPath(metadata['roles']['controller'])
        assert not role.is_absolute() and '..' not in role.parts
        media_binary = regular(media / str(role))
        assert sha(media_binary) == item['controller_sha256']
        verified = subprocess.run(
            ['sh', str(media / 'media.sh'), 'verify'], cwd=media,
            stdin=subprocess.DEVNULL, capture_output=True, timeout=120,
        )
        assert verified.returncode == 0 and (
            b'OFFLINE_MEDIA_VERIFIED profile=' + handoff['profile'].encode()
        ) in verified.stdout, 'new complete medium formal verify refused'
        media_proof = dict(
            media_directory=str(media), media_entry_sha256=medium['entry_sha256'],
            media_checksums_sha256=medium['checksums_sha256'], formal_medium_verify_exit=0,
            binary=str(media_binary),
        )
    return dict(
        status='verified',
        directory=str(directory),
        binary=str(directory / 'meshstrata-controller'),
        controller_sha256=item['controller_sha256'],
        archive_sha256=item['archive_sha256'],
        signed_index_sha256=item['signed_index_sha256'],
        manifest_sha256=item['manifest_sha256'],
        key_sha256=item['public_key_sha256'],
        index_sha256=item['frontend_index_sha256'],
        frontend_manifest_sha256=item['frontend_manifest_sha256'],
        version=manifest['version'],
        build_commit=manifest['build_commit'],
        assets=assets,
    ) | media_proof


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('handoff', type=pathlib.Path)
    parser.add_argument('--signed-controller-only', action='store_true')
    args = parser.parse_args()
    value = check(args.handoff, require_ready=not args.signed_controller_only)
    # Public output contains only role fingerprints, never the full raw handoff.
    print(json.dumps({k: v for k, v in value.items() if k not in ('assets', 'directory', 'binary')}))
    return 0 if value['status'] == 'verified' else 3


if __name__ == '__main__':
    raise SystemExit(main())
