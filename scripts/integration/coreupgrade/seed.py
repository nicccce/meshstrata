#!/usr/bin/env python3
"""Prepare clean owned distro metadata, never clone an installed identity."""
import argparse,json,os,re,shutil,sys
from pathlib import Path
sys.dont_write_bytecode=True
from environment import ROOT,owned,resources
p=argparse.ArgumentParser();p.add_argument('run',type=Path);p.add_argument('--platform',choices=['ubuntu','alpine'],required=True);p.add_argument('--case',required=True);a=p.parse_args();run,ram=owned(a.run)
assert re.fullmatch('[a-z0-9_-]{1,36}',a.case)
src=ROOT/'.local/b16service/run1'/(a.platform+'-root');assert not Path((src/'.b16s-cgroup').read_text().strip()).exists()
root=ram/(a.case+'-root');assert not root.exists();before=resources(run,anticipated=300<<20);os.umask(0o077);root.mkdir(mode=0o755);root.chmod(0o755)
for n in ('usr','bin','sbin','lib','lib64'):
 base=src/n
 if base.is_symlink():(root/n).symlink_to(base.readlink())
 elif base.is_dir():(root/n).mkdir(mode=0o755);(root/n).chmod(0o755)
def ignore(folder,names):return [n for n in names if 'meshstrata' in n]
shutil.copytree(src/'etc',root/'etc',symlinks=True,ignore=ignore)
for n in ('passwd','shadow','group','gshadow'):
 f=root/'etc'/n
 if f.exists():f.write_bytes(b''.join(l for l in f.read_bytes().splitlines(keepends=True)if not l.startswith((b'meshstrata-node:',b'meshstrata-controller:'))))
for n in ('proc','sys','dev','run','tmp','root','opt','home','work','packages','packages/rc4','packages/b16','upgrade','trusted','secure','var','var/lib','var/log','var/cache','var/tmp'):
 f=root/n;f.mkdir(mode=0o755,parents=True,exist_ok=True);f.chmod(0o755)
for n in ('root','trusted','secure'):(root/n).chmod(0o700)
for n in ('tmp','var/tmp'):(root/n).chmod(0o1777)
assert not(root/'etc/meshstrata-node').exists()and not(root/'var/lib/meshstrata-node').exists()
(root/'.meshstrata-coreupgrade').write_text(json.dumps(dict(run=str(run),case=a.case,platform=a.platform)))
(run/'cases').mkdir(mode=0o700,exist_ok=True)
meta=dict(root=str(root),platform=a.platform,model='fresh-q1b-signed-install',source=str(src),resources_before=before,old_state_copied=False,source_product_paths_excluded=True)
(run/'cases'/(a.case+'.json')).write_text(json.dumps(meta,indent=2)+'\n');print('clean private RAM root prepared; no product/account/identity copied')
