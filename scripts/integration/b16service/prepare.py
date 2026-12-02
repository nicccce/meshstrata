#!/usr/bin/env python3
"""Small clean copies of reviewed distro userspaces, preserving old test roots."""
import hashlib,json,os,shutil,sys
from pathlib import Path
sys.dont_write_bytecode=True
from environment import ROOT,excluded
os.umask(0o077);run=Path(sys.argv[1]).resolve();assert run.parent==ROOT/'.local/b16service'and not run.exists();assert shutil.disk_usage(ROOT).free>400<<20
run.mkdir(mode=0o700);(run/'owner.json').write_text(json.dumps(dict(purpose='B16 actual init-service candidate verification',host_services_allowed=False)))
proof={}
for name in ('ubuntu','alpine'):
 src=ROOT/'.local/i04installjourney/run1'/(name+'-root');dest=run/(name+'-root')
 assert not Path((src/'.ij-cgroup').read_text().strip()).exists()
 def ignore(folder,names):
  rel=Path(folder).relative_to(src)
  return [n for n in names if excluded(str(rel/n))or str(rel/n).startswith(('var/lib/apt/','var/log/','var/cache/','prerequisite/'))or n.startswith(('.ij-','.meshstrata-'))]
 shutil.copytree(src,dest,symlinks=True,ignore=ignore)
 for directory in ('proc','sys','dev','run','tmp','root','var/log','var/cache','var/lib/apt/lists','offline','trusted','secure'):(dest/directory).mkdir(parents=True,exist_ok=True)
 for db in ('passwd','group','shadow','gshadow'):
  path=dest/'etc'/db
  if path.exists():path.write_bytes(b''.join(line for line in path.read_bytes().splitlines(keepends=True)if not line.startswith(b'meshstrata-node:')))
 dest.chmod(0o755);(dest/'tmp').chmod(0o1777);(dest/'.meshstrata-b16service').write_text(name+'\n')
 assert not(dest/'etc/meshstrata-node').exists()and not(dest/'var/lib/meshstrata-node').exists()
 if name=='alpine':assert not(dest/'usr/bin/openssl').exists()
 proof[name]=dict(source=str(src),os_release=(dest/'etc/os-release').read_text(),clean_product_paths=True,source_untouched=True,apt_cache_and_lists_omitted=True)
(run/'environment-prepared.json').write_text(json.dumps(proof,indent=2)+'\n');print('clean own Ubuntu/systemd and no-OpenSSL Alpine/OpenRC roots prepared; no product installed')
