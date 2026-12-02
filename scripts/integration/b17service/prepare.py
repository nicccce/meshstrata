#!/usr/bin/env python3
"""Private writable etc/var; immutable OS trees mounted read-only at boot."""
import hashlib,json,os,shutil,sys
from pathlib import Path
sys.dont_write_bytecode=True
from environment import ROOT
os.umask(0o077);run=Path(sys.argv[1]).resolve();assert run.parent==ROOT/'.local/b17service'and not run.exists();run.mkdir(mode=0o700);(run/'owner.json').write_text(json.dumps(dict(purpose='B17 controller-only/both independent service roles',host_services_allowed=False)))
proof={}
for name in ('ubuntu','alpine'):
 src=ROOT/'.local/b16service/run1'/(name+'-root');assert(src/'.meshstrata-b16service').read_text()==name+'\n';assert not Path((src/'.b16s-cgroup').read_text().strip()).exists()
 dest=run/(name+'-root');dest.mkdir(mode=0o755);dest.chmod(0o755)
 for n in ('usr','bin','sbin','lib','lib64'):
  p=src/n
  if p.is_symlink():(dest/n).symlink_to(p.readlink())
  elif p.is_dir():(dest/n).mkdir(mode=0o755)
 for n in ('etc','var'):
  def ignore(folder,names):
   rel=Path(folder).relative_to(src)
   banned=('etc/meshstrata-node','etc/systemd/system/meshstrata-node.service','etc/systemd/system/multi-user.target.wants/meshstrata-node.service','etc/init.d/meshstrata-node','etc/runlevels/default/meshstrata-node','var/lib/meshstrata-node','var/cache','var/log','var/lib/apt')
   return [f for f in names if any(str(rel/f)==b or str(rel/f).startswith(b+'/')for b in banned)]
  shutil.copytree(src/n,dest/n,symlinks=True,ignore=ignore)
 for n in ('proc','sys','dev','run','tmp','root','opt','home','candidate','trusted','secure','var/log','var/cache'):(dest/n).mkdir(mode=0o755,parents=True,exist_ok=True);(dest/n).chmod(0o755)
 for db in ('passwd','group','shadow','gshadow'):
  p=dest/'etc'/db
  if p.exists():p.write_bytes(b''.join(l for l in p.read_bytes().splitlines(keepends=True)if not l.startswith((b'meshstrata-node:',b'meshstrata-controller:'))))
 (dest/'.meshstrata-b17service').write_text(name+'\n');(dest/'tmp').chmod(0o1777)
 files=['etc/meshstrata-node/agent.json','var/lib/meshstrata-node/identity/management-identity.json','var/lib/meshstrata-node/setup/material.json','opt/meshstrata-node/meshstrata-agent','opt/meshstrata-node/mihomo']
 proof[name]=dict(source=str(src),os_release=(src/'etc/os-release').read_text(),source_file_sha256={f:hashlib.sha256((src/f).read_bytes()).hexdigest()for f in files},static_readonly_mounts=['usr','bin','sbin','lib','lib64'],clean_product_paths=True)
(run/'environment-prepared.json').write_text(json.dumps(proof,indent=2)+'\n');print('two thin private writable roots prepared; old distro trees not copied or modified')
