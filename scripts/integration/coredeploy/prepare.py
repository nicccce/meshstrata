#!/usr/bin/env python3
"""Small mutable distro roots in own RAM directory; old OS trees stay read-only."""
import hashlib,json,os,pathlib,shutil,sys,tempfile,time
sys.dont_write_bytecode=True
ROOT=pathlib.Path(__file__).resolve().parents[3]
def sha(p):
 with p.open('rb')as f:return hashlib.file_digest(f,'sha256').hexdigest()
def main():
 run=pathlib.Path(sys.argv[1]).resolve();assert run.parent==ROOT/'.local/coredeploy';os.umask(0o077);run.parent.mkdir(mode=0o700,exist_ok=True);run.mkdir(mode=0o700,exist_ok=True);assert not(run/'prepared.json').exists(),'preparation already complete'
 free=shutil.disk_usage('/tmp').free;assert free>(128+170)<<20,'insufficient RAM workspace for serial both install and small cold recovery'
 if(run/'owner.json').exists():
  owner=json.loads((run/'owner.json').read_text());assert owner['purpose']=='independent signed egress Controller delivery and B18 cold recovery';ram=pathlib.Path(owner['ram_base']);assert ram.parent==pathlib.Path('/tmp')and ram.name.startswith('meshstrata-coredeploy-')and(ram/'owner.json').read_bytes()==(run/'owner.json').read_bytes();assert not list(ram.glob('*/.cd-cgroup'))
 else:
  ram=pathlib.Path(tempfile.mkdtemp(prefix='meshstrata-coredeploy-',dir='/tmp'));ram.chmod(0o700);owner=dict(purpose='independent signed egress Controller delivery and B18 cold recovery',host_services_allowed=False,source_root=str(ROOT),created_utc=time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),ram_base=str(ram));(run/'owner.json').write_text(json.dumps(owner,indent=2));(ram/'owner.json').write_bytes((run/'owner.json').read_bytes());(run/'ram-base').write_text(str(ram)+'\n')
 (run/'cases').mkdir(mode=0o700,exist_ok=True);sources={}
 for name in('ubuntu','alpine'):
  src=ROOT/'.local/b16service/run1'/(name+'-root');assert(src/'.meshstrata-b16service').read_text()==name+'\n';assert not pathlib.Path((src/'.b16s-cgroup').read_text().strip()).exists();dest=ram/(name+'-root');dest.mkdir(mode=0o755,exist_ok=True);dest.chmod(0o755);assert not(dest/'etc/meshstrata-controller').exists()and not(dest/'etc/meshstrata-node').exists()
  for part in('usr','bin','sbin','lib','lib64'):
   p=src/part
   if p.is_symlink():
    if(dest/part).is_symlink():assert(dest/part).readlink()==p.readlink()
    else:(dest/part).symlink_to(p.readlink())
   elif p.is_dir():(dest/part).mkdir(mode=0o755,exist_ok=True)
  if not(dest/'.meshstrata-coredeploy').exists():
   for part in('etc','var'):
    def ignore(folder,names):
     rel=pathlib.Path(folder).relative_to(src);banned=('etc/meshstrata-node','etc/systemd/system/meshstrata-node.service','etc/systemd/system/multi-user.target.wants/meshstrata-node.service','etc/init.d/meshstrata-node','etc/runlevels/default/meshstrata-node','var/lib/meshstrata-node','var/cache','var/log','var/lib/apt')
     return[n for n in names if any(str(rel/n)==b or str(rel/n).startswith(b+'/')for b in banned)]
    shutil.copytree(src/part,dest/part,symlinks=True,ignore=ignore,dirs_exist_ok=True)
  for part in('proc','sys','dev','run','tmp','root','opt','home','candidate','trusted','secure','packages','srv','var/log','var/cache'):(dest/part).mkdir(mode=0o755,parents=True,exist_ok=True);(dest/part).chmod(0o755)
  for db in('passwd','group','shadow','gshadow'):
   p=dest/'etc'/db
   if p.exists():p.write_bytes(b''.join(x for x in p.read_bytes().splitlines(keepends=True)if not x.startswith((b'meshstrata-node:',b'meshstrata-controller:'))))
  (dest/'tmp').chmod(0o1777);meta=dict(run=str(run),case=name,platform=name);(dest/'.meshstrata-coredeploy').write_text(json.dumps(meta));(run/'cases'/(name+'.json')).write_text(json.dumps(dict(root=str(dest),platform=name),indent=2));files=['etc/meshstrata-node/agent.json','var/lib/meshstrata-node/identity/management-identity.json','var/lib/meshstrata-node/setup/material.json','opt/meshstrata-node/meshstrata-agent','opt/meshstrata-node/mihomo'];sources[name]=dict(source=str(src),records={p:sha(src/p)for p in files})
 baseline=ROOT/'.local/b16rc-delivery/meshstrata-b16-local-rc1';role_sizes={n:(baseline/'roles/node'/n).stat().st_size for n in('meshstrata-controller','meshstrata-agent','mihomo')};new_controller=(ROOT/'.local/core-egress-release/controller-egress-recovery-v1/meshstrata-controller').stat().st_size;estimated=sum(role_sizes.values())+new_controller;report=dict(status='prepared_waiting_for_executable_delivery_handoff',sources=sources,installed_both_binary_bytes=estimated,anticipated_extra_payload_staging_bytes=24<<20,reserve_tmp_bytes=128<<20,resources=dict(root_free_bytes=shutil.disk_usage(ROOT).free,tmp_free_bytes=shutil.disk_usage('/tmp').free,meminfo={x.split(':')[0]:x.split(':')[1].strip()for x in pathlib.Path('/proc/meminfo').read_text().splitlines()if x.startswith(('MemAvailable:','SwapFree:'))}),strategy='serial platforms; mutable roots and installation outputs only in own RAM directory; old static OS directories read-only; no role package copy or build; candidate contract still required')
 (run/'prepared.json').write_text(json.dumps(report,indent=2));print(json.dumps(dict(status=report['status'],installed_binary_bytes=estimated,tmp_free_bytes=report['resources']['tmp_free_bytes'],root_free_bytes=report['resources']['root_free_bytes'])))
if __name__=='__main__':main()
