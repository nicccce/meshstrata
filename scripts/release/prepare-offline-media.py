#!/usr/bin/env python3
"""Prepare the fixed Linux amd64 offline medium without building or signing."""
import argparse
import ctypes
import errno
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import platform
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parents[2]
PROFILE = 'b16-egress-controller-v1'
INPUTS = [
    ('b16_archive', 'meshstrata-b16-local-rc1', '48b58d2eb40d4cc5d5d14f0b33e6e0aded47084f67bad17b6baf10d3b462615e'),
    ('controller_archive', 'controller-egress-recovery-v1', '79fdd6db07eac7d7c8283cea786605239dea3f5b84b028394addd4a480e352ee'),
    ('service_archive', 'egress-service-profile-v1', '454f93338d81da904fde0ff345752c45873ab2723948348fdb7ec277f16fd9fb'),
]


class Refused(Exception):
    pass


def digest(stream):
    h = hashlib.sha256()
    for block in iter(lambda: stream.read(128 << 10), b''):
        h.update(block)
    return h.hexdigest()


def sha(path):
    with Path(path).open('rb') as f:
        return digest(f)


def safe_parent(path):
    for p in [path, *path.parents]:
        s = p.lstat()
        sticky = p != path and s.st_uid == 0 and s.st_mode & stat.S_ISVTX
        if not stat.S_ISDIR(s.st_mode) or s.st_uid not in (0, os.geteuid()) or (s.st_mode & 0o022 and not sticky):
            raise Refused('UNSAFE_DESTINATION_PARENT')


def members(tar, top):
    seen = set()
    total = 0
    result = tar.getmembers()
    if not result or len(result) > 10000:
        raise Refused('ARCHIVE_LAYOUT_INVALID')
    for m in result:
        n = PurePosixPath(m.name)
        if (not m.name or any(c in m.name for c in '\n\r\\\x00') or str(n) != m.name or
                n.is_absolute() or '..' in n.parts or n.parts[0] != top or m.name in seen or
                not (m.isdir() or m.isfile()) or m.size < 0 or m.size > 192 << 20):
            raise Refused('ARCHIVE_LAYOUT_INVALID')
        seen.add(m.name)
        total += m.size
    if total > 512 << 20:
        raise Refused('ARCHIVE_SIZE_INVALID')
    return result, total


def extract(tar, items, destination):
    for m in items:
        target = destination.joinpath(*PurePosixPath(m.name).parts)
        if m.isdir():
            target.mkdir(mode=0o755, parents=True, exist_ok=True)
            target.chmod(0o755)
        else:
            target.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
            with tar.extractfile(m) as src, target.open('xb') as dst:
                shutil.copyfileobj(src, dst, 128 << 10)
                os.fchmod(dst.fileno(), 0o755 if m.mode & 0o111 else 0o644)
                dst.flush()
                os.fsync(dst.fileno())


def verify(destination):
    # These are original signed native verifiers, not a new outer signature.
    for args in [['sh', str(destination / 'media.sh'), 'verify']]:
        r = subprocess.run(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if r.returncode:
            raise Refused('ORIGINAL_FORMAL_VERIFY_FAILED')
    return 'original_B16_rc_and_fixed_service_profile_verified'


def sync_dir(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def publish(stage, destination):
    libc = ctypes.CDLL(None, use_errno=True)
    rename = getattr(libc, 'renameat2', None)
    if rename is None:
        raise Refused('ATOMIC_NOREPLACE_UNAVAILABLE')
    rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    rename.restype = ctypes.c_int
    if rename(-100, os.fsencode(stage), -100, os.fsencode(destination), 1):
        if ctypes.get_errno() == errno.EEXIST:
            raise Refused('DESTINATION_EXISTS')
        raise Refused('ATOMIC_PUBLICATION_FAILED')
    sync_dir(destination.parent)


def expected_metadata():
    return {'contract': 'meshstrata.offline-media.v1', 'profile': PROFILE, 'status': 'local_rc',
            'os': 'linux', 'architecture': 'amd64', 'new_signature': False,
            'archives': [{'directory': 'releases/' + top, 'source_archive_sha256': pin} for _, top, pin in INPUTS],
            'roles': {'controller': 'releases/controller-egress-recovery-v1/meshstrata-controller',
                      'agent': 'releases/meshstrata-b16-local-rc1/roles/node/meshstrata-agent',
                      'installer': 'releases/meshstrata-b16-local-rc1/roles/node/meshstrata-installer',
                      'recovery': 'releases/meshstrata-b16-local-rc1/roles/recovery/meshstrata-recovery'},
            'entry_sha256': sha(ROOT / 'scripts/release/offline-media/media.sh'),
            'guide_sha256': sha(ROOT / 'documents/deployment/OFFLINE-MEDIA.md')}


def metadata_bytes(metadata):
    return (json.dumps(metadata, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode()


def trusted_inventory(opened, metadata):
    files = {}
    for entry in opened:
        if isinstance(entry, tuple):
            tar, items, _ = entry
            for m in items:
                if m.isfile():
                    with tar.extractfile(m) as src:
                        files['releases/' + m.name] = digest(src)
    files['media.sh'] = metadata['entry_sha256']
    files['开始使用.md'] = metadata['guide_sha256']
    files['MEDIA.json'] = hashlib.sha256(metadata_bytes(metadata)).hexdigest()
    checksums = ''.join(files[name] + '  ' + name + '\n' for name in sorted(files)).encode()
    files['SHA256SUMS'] = hashlib.sha256(checksums).hexdigest()
    return files, checksums


def recheck_inputs(opened):
    archives = [entry[2] for entry in opened if isinstance(entry, tuple)]
    for stream, (_, _, pin) in zip(archives, INPUTS):
        position = stream.tell()
        stream.seek(0)
        actual = digest(stream)
        stream.seek(position)
        if actual != pin:
            raise Refused('INPUT_ARCHIVE_CHANGED')


def verify_inventory(destination, expected):
    safe_parent(destination)
    actual = {}
    for p in destination.rglob('*'):
        s = p.lstat()
        if (s.st_uid not in (0, os.geteuid()) or s.st_mode & 0o022 or
                not (stat.S_ISDIR(s.st_mode) or stat.S_ISREG(s.st_mode))):
            raise Refused('MEDIA_INVENTORY_MISMATCH')
        if stat.S_ISREG(s.st_mode):
            actual[p.relative_to(destination).as_posix()] = sha(p)
    if actual != expected:
        raise Refused('MEDIA_INVENTORY_MISMATCH')


def receipt(destination, state):
    return {'status': state, 'directory': str(destination), 'profile': PROFILE,
            'media_json_sha256': sha(destination / 'MEDIA.json'),
            'checksums_sha256': sha(destination / 'SHA256SUMS'),
            'entry_sha256': sha(destination / 'media.sh'),
            'files': sum(1 for p in destination.rglob('*') if p.is_file()),
            'bytes': sum(p.stat().st_size for p in destination.rglob('*') if p.is_file()),
            'formal_verify': 'original_B16_rc_and_fixed_service_profile_verified', 'new_signature': False}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--b16-archive', required=True, type=Path)
    p.add_argument('--controller-archive', required=True, type=Path)
    p.add_argument('--service-archive', required=True, type=Path)
    p.add_argument('--destination', required=True, type=Path)
    a = p.parse_args()
    if sys.platform != 'linux' or platform.machine() not in ('x86_64', 'amd64'):
        raise Refused('MAINTENANCE_PLATFORM_UNSUPPORTED')
    destination = Path(os.path.abspath(a.destination))
    if '\n' in str(destination) or '\r' in str(destination):
        raise Refused('DESTINATION_INVALID')
    safe_parent(destination.parent)
    metadata = expected_metadata()
    opened = []
    stage = None
    try:
        total = 0
        for flag, top, pin in INPUTS:
            fd = os.open(getattr(a, flag), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            f = os.fdopen(fd, 'rb')
            opened.append(f)
            s = os.fstat(fd)
            if (not stat.S_ISREG(s.st_mode) or s.st_uid not in (0, os.geteuid()) or
                    s.st_mode & 0o022 or s.st_size > 256 << 20 or
                    digest(f) != pin):
                raise Refused('INPUT_ARCHIVE_UNTRUSTED')
            f.seek(0)
            tar = tarfile.open(fileobj=f, mode='r:gz')
            items, size = members(tar, top)
            total += size
            opened.append(tar)
            opened.append((tar, items, f))
        inventory, checksums = trusted_inventory(opened, metadata)
        recheck_inputs(opened)
        if destination.exists() or destination.is_symlink():
            if destination.is_symlink() or not destination.is_dir():
                raise Refused('DESTINATION_EXISTS')
            verify_inventory(destination, inventory)
            verify(destination)
            print(json.dumps(receipt(destination, 'already_ready'), ensure_ascii=False))
            return
        if shutil.disk_usage(destination.parent).free < total + (64 << 20):
            raise Refused('INSUFFICIENT_DESTINATION_SPACE')
        stage = Path(tempfile.mkdtemp(prefix='.offline-media-stage-', dir=destination.parent))
        (stage / 'releases').mkdir(mode=0o755)
        for entry in opened:
            if isinstance(entry, tuple):
                extract(entry[0], entry[1], stage / 'releases')
        shutil.copyfile(ROOT / 'scripts/release/offline-media/media.sh', stage / 'media.sh')
        (stage / 'media.sh').chmod(0o755)
        shutil.copyfile(ROOT / 'documents/deployment/OFFLINE-MEDIA.md', stage / '开始使用.md')
        (stage / '开始使用.md').chmod(0o644)
        (stage / 'MEDIA.json').write_bytes(metadata_bytes(metadata))
        (stage / 'MEDIA.json').chmod(0o644)
        (stage / 'SHA256SUMS').write_bytes(checksums)
        (stage / 'SHA256SUMS').chmod(0o644)
        for f in [stage / 'media.sh', stage / '开始使用.md', stage / 'MEDIA.json', stage / 'SHA256SUMS']:
            with f.open('rb') as stream:
                os.fsync(stream.fileno())
        for folder in sorted([p for p in stage.rglob('*') if p.is_dir()], key=lambda p: len(p.parts), reverse=True):
            sync_dir(folder)
        stage.chmod(0o755)
        sync_dir(stage)
        verify_inventory(stage, inventory)
        verify(stage)
        recheck_inputs(opened)
        publish(stage, destination)
        stage = None
        verify_inventory(destination, inventory)
        verify(destination)  # Same bytes and relative entries at a different absolute path.
        print(json.dumps(receipt(destination, 'ready'), ensure_ascii=False))
    except BaseException:
        if stage is not None:
            print('Incomplete own stage retained: ' + str(stage), file=sys.stderr)
        raise
    finally:
        for item in reversed(opened):
            if not isinstance(item, tuple):
                item.close()


if __name__ == '__main__':
    try:
        main()
    except (Refused, OSError, tarfile.TarError) as e:
        print(str(e) if isinstance(e, Refused) else 'OFFLINE_MEDIA_IO_FAILURE', file=sys.stderr)
        raise SystemExit(1)
