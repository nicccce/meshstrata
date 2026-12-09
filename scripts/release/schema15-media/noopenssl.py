#!/usr/bin/env python3
"""Run only in an owned mount namespace with OpenSSL masked, no installation."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import time


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--media', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    assert os.readlink('/proc/self/ns/mnt') != os.readlink('/proc/1/ns/mnt')
    assert shutil.which('openssl') is None, 'actual no-OpenSSL path required'
    assert not args.output.exists()
    node = args.media / 'roles/node'
    base = ['sh', str(node / 'install.sh'), '--trust-key', str(node / 'review-key.pub'), '--trust-key-sha256', sha(node / 'review-key.pub'), '--verify-only']
    began, checks = time.monotonic(), []
    for label, extra, expected in [('missing', [], False), ('wrong', ['--installer-sha256', '0' * 64], False), ('correct', ['--installer-sha256', sha(node / 'meshstrata-installer')], True)]:
        result = subprocess.run(base + extra, stdin=subprocess.DEVNULL, capture_output=True, timeout=60)
        assert (result.returncode == 0) == expected, label
        checks.append(dict(installer_pin=label, exit_code=result.returncode, expected_success=expected))
    result = subprocess.run(['sh', str(args.media / 'media.sh'), 'node', '--verify-only'], stdin=subprocess.DEVNULL, capture_output=True, timeout=90)
    assert result.returncode == 0
    checks.append(dict(public_media_node_verify_only=True, exit_code=result.returncode))
    output = dict(status='passed', openssl_available=False, checks=checks, seconds=round(time.monotonic() - began, 3),
        scope='Actual frozen bootstrap and public media entry with OpenSSL unavailable in own mount namespace and private tmpfs. Not an Alpine/OpenRC installation result.')
    args.output.write_text(json.dumps(output, indent=2) + '\n')
    print(json.dumps(output, indent=2))


if __name__ == '__main__':
    main()
