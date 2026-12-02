#!/usr/bin/env python3
"""Fixed P1 archive plus this task's exact allowlisted changed files only."""
import hashlib,io,json,subprocess,tarfile
from pathlib import Path
import shutil,sys
root=Path(__file__).resolve().parents[3]
base='08a79bc87154c67a28fee83468ed5e201fef5a18'
out=root/'.local/i04b11'/sys.argv[1]
assert not out.exists() and out.parent==root/'.local/i04b11'
allowed=['controller/web/src/features/'+f for f in ['subscriptions','rule-profiles','activity','overview']]+['controller/web/src/data/b11','scripts/integration/i04b11']
paths=[]
for directory in allowed:
 for path in (root/directory).rglob('*'):
  if not path.is_file() or path.is_symlink(): continue
  rel=path.relative_to(root).as_posix()
  old=subprocess.run(['git','show',base+':'+rel],cwd=root,capture_output=True)
  if old.returncode or old.stdout!=path.read_bytes(): paths.append(rel)
out.mkdir(mode=0o700)
with tarfile.open(fileobj=io.BytesIO(subprocess.check_output(['git','archive',base],cwd=root))) as archive: archive.extractall(out,filter='data')
for rel in paths:
 target=out/rel;target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(root/rel,target)
manifest={'base':base,'overlay':{rel:hashlib.sha256((out/rel).read_bytes()).hexdigest() for rel in sorted(paths)}}
(out/'candidate.json').write_text(json.dumps(manifest,indent=2)+'\n')
(out/'controller/web/node_modules').symlink_to(root/'controller/web/node_modules',target_is_directory=True)
(out/'.local').mkdir(exist_ok=True)
(out/'.local/frontend-check.lock').symlink_to(root/'.local/frontend-check.lock')
print(out)
