#!/usr/bin/env python3
"""Frozen P1 archive with B10-only exact overlay; no Git writes."""
import hashlib
import io
import json
from pathlib import Path
import shutil
import subprocess
import tarfile
ROOT = Path(__file__).resolve().parents[3]
BASE = '08a79bc87154c67a28fee83468ed5e201fef5a18'
ALLOWED = ['controller/web/src/features/routes', 'controller/web/src/features/route-editor', 'controller/web/src/features/egress', 'controller/web/src/data/b10', 'scripts/integration/i04b10']
if __name__ == '__main__':
    import sys
    out = ROOT/'.local/i04b10'/sys.argv[1]
    assert out.parent == ROOT/'.local/i04b10' and not out.exists()
    changed = subprocess.check_output(['git','diff','--name-only',BASE,'--',*ALLOWED],cwd=ROOT,text=True).splitlines()
    added = subprocess.check_output(['git','ls-files','--others','--exclude-standard','--',*ALLOWED],cwd=ROOT,text=True).splitlines()
    paths = sorted(set(path for path in changed+added if '__pycache__' not in Path(path).parts))
    out.mkdir(mode=0o700)
    raw = subprocess.check_output(['git', 'archive', BASE], cwd=ROOT)
    with tarfile.open(fileobj=io.BytesIO(raw)) as archive:
        archive.extractall(out, filter='data')
    for path in paths:
        assert not (ROOT/path).is_symlink()
        dest = out/path
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT/path,dest)
    (out/'controller/web/node_modules').symlink_to(ROOT/'controller/web/node_modules',target_is_directory=True)
    (out/'candidate.json').write_text(json.dumps({'base': BASE, 'overlay': {p: hashlib.sha256((out/p).read_bytes()).hexdigest() for p in paths}},indent=2)+'\n')
    print(out)
