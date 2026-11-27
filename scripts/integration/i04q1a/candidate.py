#!/usr/bin/env python3
"""Fixed committed archive plus explicit candidate overlay; never walks T02 drafts."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import shutil
import subprocess
import tarfile

ROOT = Path(__file__).resolve().parents[3]
BLOCKED = ('agent/integration/t02-artifact/', 'scripts/integration/t02/', 'scripts/integration/__pycache__/', 'scripts/integration/d07/', 'documents/backend-delivery/D07', '.local/d07/')

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--base', required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--overlay', type=Path, required=True, help='JSON array of exact repo-relative files')
    args = parser.parse_args()
    base = subprocess.check_output(['git', 'rev-parse', '--verify', args.base+'^{commit}'], cwd=ROOT, text=True).strip()
    assert base == args.base and len(base) == 40
    out = args.out.resolve()
    assert out.is_relative_to(ROOT/'.local/i04q1a') and not out.exists()
    paths = json.loads(args.overlay.read_text())
    assert isinstance(paths, list) and len(paths) == len(set(paths))
    for path in paths:
        p = Path(path)
        assert not p.is_absolute() and '..' not in p.parts and not path.startswith(BLOCKED)
        assert '/features/' not in path and not path.startswith(('controller/web/src/data/b09/','controller/web/src/data/b10/','controller/web/src/data/b11/'))
        assert (ROOT/p).is_file() and not (ROOT/p).is_symlink()
    out.mkdir(mode=0o700)
    raw = subprocess.check_output(['git', 'archive', base], cwd=ROOT)
    with tarfile.open(fileobj=io.BytesIO(raw)) as archive:
        archive.extractall(out, filter='data')
    for path in paths:
        target = out/path
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT/path, target)
    manifest = dict(base=base, overlay={p:hashlib.sha256((out/p).read_bytes()).hexdigest() for p in paths})
    (out/'candidate.json').write_text(json.dumps(manifest, indent=2)+'\n')
    print(out)

if __name__ == '__main__':
    main()
