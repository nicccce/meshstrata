"""Read actual owned log files and compare bounded JSON records, without replay."""
import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import time


def snapshot(state, component):
    deadline = time.monotonic() + 1
    while True:
        try:
            return _snapshot(state, component)
        except (FileNotFoundError, BlockingIOError, json.JSONDecodeError):
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.02)


def _snapshot(state, component):
    assert component in ('controller', 'agent')
    directory = Path(state) / 'logs'
    info = directory.lstat()
    assert stat.S_ISDIR(info.st_mode) and stat.S_IMODE(info.st_mode) == 0o700
    assert info.st_uid == os.geteuid()
    rows, entries = [], []
    # Open with NOFOLLOW and audit the opened identity; do not follow an unsafe
    # fixture path or count a symlink/hardlink as a product-owned log stream.
    for path in sorted(directory.iterdir()):
        match = re.fullmatch(component + r'\.(\d{19})\.log', path.name)
        if not match:
            continue
        descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
        try:
            meta = os.fstat(descriptor)
            assert stat.S_ISREG(meta.st_mode) and stat.S_IMODE(meta.st_mode) == 0o600
            assert meta.st_uid == os.geteuid()
            if meta.st_nlink == 0:
                raise BlockingIOError('owned log was retired after open')
            assert meta.st_nlink == 1
            assert meta.st_size <= 8 << 20, 'QA scan refuses unexpectedly large file'
            with os.fdopen(descriptor, 'rb', closefd=False) as stream:
                body = stream.read((8 << 20) + 1)
            assert len(body) <= 8 << 20
            after = os.fstat(descriptor)
            named = path.stat(follow_symlinks=False)
            if (after.st_size != meta.st_size or after.st_mtime_ns != meta.st_mtime_ns or
                    named.st_ino != meta.st_ino):
                raise BlockingIOError('log changed during read')
            records = [json.loads(line) for line in body.splitlines()]
            for record in records:
                assert record['level'] in ('DEBUG', 'INFO', 'WARN', 'ERROR')
                instant = datetime.datetime.fromisoformat(record['time'].replace('Z', '+00:00'))
                assert instant.tzinfo is not None
            entries.extend(records)
            rows.append(dict(name=path.name, inode=meta.st_ino, bytes=len(body),
                             born_ns=int(match[1]), sha256=hashlib.sha256(body).hexdigest(),
                             records=len(records)))
        finally:
            os.close(descriptor)
    return dict(observed_at=time.time(), component=component, files=rows,
                bytes=sum(row['bytes'] for row in rows), records=entries)


def limits(observed, policy):
    assert len(observed['files']) <= policy['files']
    assert observed['bytes'] <= policy['total_bytes']
    assert all(row['bytes'] <= policy['file_bytes'] for row in observed['files'])


def public(observed):
    # Actual message bodies stay private, even though production already filters
    # them. Reports retain only file identities, sizes and per-level counts.
    rows = observed['records']
    return {**{key: value for key, value in observed.items() if key != 'records'},
            'levels': {level: sum(row['level'] == level for row in rows)
                       for level in ('DEBUG', 'INFO', 'WARN', 'ERROR')}}
