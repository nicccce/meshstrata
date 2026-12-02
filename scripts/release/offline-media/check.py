#!/usr/bin/env python3
"""Directed offline-media checks; requires the three approved archives and ready medium.

Never installs a service. A second temporary preparation exercises fresh
extraction, then moves that independent directory before relative verification.
"""
import argparse
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time

ROOT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location('prepare_media', ROOT / 'scripts/release/prepare-offline-media.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def run(args, ok=True, contains=None, cwd=None):
    r = subprocess.run(args, cwd=cwd, stdin=subprocess.DEVNULL, capture_output=True, text=True)
    assert (r.returncode == 0) == ok, (args, r.returncode, r.stdout, r.stderr)
    assert contains is None or contains in r.stdout + r.stderr, (args, r.stdout, r.stderr)
    return r


def main():
    started = time.monotonic()
    p = argparse.ArgumentParser(description=__doc__)
    for flag in ['b16-archive', 'controller-archive', 'service-archive', 'media']:
        p.add_argument('--' + flag, required=True, type=Path)
    a = p.parse_args()
    medium = a.media.resolve()
    command = [sys.executable, '-B', str(ROOT / 'scripts/release/prepare-offline-media.py')]
    for flag in ['b16_archive', 'controller_archive', 'service_archive']:
        command += ['--' + flag.replace('_', '-'), str(getattr(a, flag).resolve())]
    before = {p.relative_to(medium).as_posix(): module.sha(p) for p in medium.rglob('*') if p.is_file()}
    checks = []
    # Repeated requests must authenticate all explicit input archives too.
    run(command + ['--destination', str(medium)], contains='already_ready')
    checks.append('repeat authentic input accepted')
    with tempfile.TemporaryDirectory(prefix='.media-check-', dir=medium.parent) as temp:
        temp = Path(temp)
        bad = temp / 'wrong.tar.gz'
        bad.write_bytes(b'wrong input\n')
        wrong = command.copy()
        wrong[wrong.index('--service-archive') + 1] = str(bad)
        run(wrong + ['--destination', str(medium)], ok=False, contains='INPUT_ARCHIVE_UNTRUSTED')
        swapped = command.copy()
        swapped[swapped.index('--controller-archive') + 1] = str(a.b16_archive.resolve())
        run(swapped + ['--destination', str(medium)], ok=False, contains='INPUT_ARCHIVE_UNTRUSTED')
        checks.append('wrong and swapped input rejected on already-ready destination')
        unknown = temp / 'existing'
        unknown.mkdir()
        (unknown / 'sentinel').write_text('preserve')
        run(command + ['--destination', str(unknown)], ok=False, contains='MEDIA_INVENTORY_MISMATCH')
        assert (unknown / 'sentinel').read_text() == 'preserve'
        checks.append('unrelated existing directory preserved')
        relocated = temp / 'moved medium with spaces'
        if shutil.disk_usage(temp).free < sum(p.stat().st_size for p in medium.rglob('*') if p.is_file()) + (64 << 20):
            raise RuntimeError('relocation check needs medium bytes + 64MiB free')
        prepared = temp / 'prepared'
        run(command + ['--destination', str(prepared)], contains='"status": "ready"')
        prepared.rename(relocated)
        run(['sh', './media.sh', 'verify'], cwd=relocated, contains='OFFLINE_MEDIA_VERIFIED')
        run(['busybox', 'sha256sum', '-c', 'SHA256SUMS'], cwd=relocated)
        checks.append('relocated relative entry and BusyBox 1.37 checksum accepted')
        # Change guide AND matching untrusted transport index together: a local
        # self-consistent checksum must not satisfy the maintenance-side check.
        guide = relocated / '开始使用.md'
        guide.unlink()
        guide.write_text('changed guide\n')
        sums = relocated / 'SHA256SUMS'
        entries = sums.read_text().splitlines()
        sums.unlink()
        sums.write_text('\n'.join(module.sha(guide) + '  开始使用.md' if line.endswith('  开始使用.md') else line for line in entries) + '\n')
        run(command + ['--destination', str(relocated)], ok=False, contains='MEDIA_INVENTORY_MISMATCH')
        checks.append('self-consistent guide and unsigned index tampering rejected')
        guide.unlink()
        shutil.copyfile(medium / '开始使用.md', guide)
        sums.unlink()
        shutil.copyfile(medium / 'SHA256SUMS', sums)
        manifest = relocated / 'releases/egress-service-profile-v1/manifest.json'
        manifest.unlink()
        manifest.write_text('{}\n')
        sums.write_text('\n'.join(module.sha(manifest) + '  releases/egress-service-profile-v1/manifest.json'
                                 if line.endswith('  releases/egress-service-profile-v1/manifest.json') else line
                                 for line in sums.read_text().splitlines()) + '\n')
        run(['sh', './media.sh', 'verify'], cwd=relocated, ok=False, contains='B17_PACKAGE_UNTRUSTED')
        checks.append('target entry rejects changed signed payload')
    after = {p.relative_to(medium).as_posix(): module.sha(p) for p in medium.rglob('*') if p.is_file()}
    assert before == after
    checks.append('accepted medium unchanged throughout checks')
    # The extraction boundary rejects noncanonical paths and link/device types.
    for name, kind in [('top/../escape', tarfile.REGTYPE), ('/top/x', tarfile.REGTYPE),
                       ('other/x', tarfile.REGTYPE), ('top/link', tarfile.SYMTYPE),
                       ('top/hard', tarfile.LNKTYPE), ('top/device', tarfile.CHRTYPE)]:
        item = tarfile.TarInfo(name)
        item.type = kind
        class Archive:
            def getmembers(self):
                return [item]
        try:
            module.members(Archive(), 'top')
            raise AssertionError('unsafe archive accepted: ' + name)
        except module.Refused:
            pass
    checks.append('traversal, wrong root, links and device entries rejected')
    print(json.dumps({'status': 'passed', 'seconds': round(time.monotonic() - started, 3), 'checks': checks}, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
