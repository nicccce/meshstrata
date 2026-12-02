#!/usr/bin/env python3
"""Create a genuinely product-empty Alpine root; mutable /opt uses owned disk."""
import pathlib,sys,json,os,shutil,stat
sys.dont_write_bytecode=True
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[3]/'scripts/integration/coredeploy'))
from environment import ROOT,owned
from support import sha
run,ram=owned(pathlib.Path(sys.argv[1]));name=sys.argv[2];assert name.startswith('alpine-openrc-first')and name.replace('-','').isalnum()and len(name)<=36;dest=ram/(name+'-root');storage=run/(name+'-opt');assert not dest.exists()and not storage.exists();base=ROOT/'.local/b16service/run1/alpine-root';assert(base/'.meshstrata-b16service').read_text()=='alpine\n';assert not pathlib.Path((base/'.b16s-cgroup').read_text().strip()).exists()
program_bytes=(ROOT/'.local/core-egress-release/controller-egress-recovery-v1/meshstrata-controller').stat().st_size+sum((ROOT/'.local/b16rc-delivery/meshstrata-b16-local-rc1/roles/node'/n).stat().st_size for n in('meshstrata-controller','meshstrata-agent','mihomo'));root_free=os.statvfs(ROOT).f_bavail*os.statvfs(ROOT).f_frsize;tmp_free=os.statvfs(ram).f_bavail*os.statvfs(ram).f_frsize;assert root_free-program_bytes>=64<<20,'disk headroom below installed roles +64MiB';assert tmp_free-(80<<20)>=128<<20,'tmpfs headroom below execution staging +128MiB';os.umask(0o077);dest.mkdir(mode=0o755);dest.chmod(0o755);storage.mkdir(mode=0o755);storage.chmod(0o755)
for part in('usr','bin','sbin','lib','lib64'):
 src=base/part
 if src.is_symlink():(dest/part).symlink_to(src.readlink())
 elif src.is_dir():(dest/part).mkdir(mode=0o755);(dest/part).chmod(0o755)
banned=('etc/meshstrata-node','etc/meshstrata-controller','etc/init.d/meshstrata-node','etc/init.d/meshstrata-controller','etc/runlevels/default/meshstrata-node','etc/runlevels/default/meshstrata-controller','var/lib/meshstrata-node','var/lib/meshstrata-controller','var/cache','var/log')
def ignore(folder,names):
 rel=pathlib.Path(folder).relative_to(base)
 return[n for n in names if any(str(rel/n)==p or str(rel/n).startswith(p+'/')for p in banned)]
for part in('etc','var'):shutil.copytree(base/part,dest/part,symlinks=True,ignore=ignore)
for db in('passwd','group','shadow','gshadow'):
 p=dest/'etc'/db
 if p.exists():p.write_bytes(b''.join(x for x in p.read_bytes().splitlines(keepends=True)if not x.startswith((b'meshstrata-node:',b'meshstrata-controller:'))))
for part in('proc','sys','dev','run','tmp','root','opt','home','candidate','addon','controller-delta','trusted','secure','packages','srv','var/log','var/cache'):(dest/part).mkdir(mode=0o755,parents=True,exist_ok=True);(dest/part).chmod(0o755)
(dest/'tmp').chmod(0o1777);meta=dict(run=str(run),case=name,platform='alpine');(dest/'.meshstrata-coredeploy').write_text(json.dumps(meta));(run/'cases'/(name+'.json')).write_text(json.dumps(dict(root=str(dest),platform='alpine')));(dest/'.readonly-programs.json').write_text('[]');mount=dict(run=str(run),case=name,storage=str(storage),root=str(dest),purpose='new first both installation owned writable opt');(dest/'.first-opt.json').write_text(json.dumps(mount));(storage/'.meshstrata-coreopenrc-opt').write_text(json.dumps(mount))
paths=('etc/meshstrata-controller','etc/meshstrata-node','var/lib/meshstrata-controller','var/lib/meshstrata-node','etc/init.d/meshstrata-controller','etc/init.d/meshstrata-node');assert all(not(dest/p).exists()for p in paths);assert not any('meshstrata-'in x for x in(dest/'etc/passwd').read_text().splitlines());proof=dict(product_paths_absent=list(paths),product_accounts_absent=True,preinstalled_role_bytes=0,programs_readonly_premounted=False,planned_program_bytes=program_bytes,root_free_before=root_free,tmp_free_before=tmp_free,root_reserve=64<<20,tmp_reserve=128<<20,private_storage=str(storage),root=str(dest),os_release_sha256=sha(base/'usr/lib/os-release'));(run/(name+'-clean-prepare.json')).write_text(json.dumps(proof,indent=2));print(json.dumps({k:proof[k]for k in('preinstalled_role_bytes','planned_program_bytes','root_free_before','tmp_free_before')}))
