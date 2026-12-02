#!/usr/bin/env python3
"""Light preparation only: preserve old installations, reserve own RAM workspace."""
import hashlib,json,os,shutil,sys,tempfile,time
from pathlib import Path
sys.dont_write_bytecode=True
ROOT=Path(__file__).resolve().parents[3]
def sha(p):
 with Path(p).open('rb')as f:return hashlib.file_digest(f,'sha256').hexdigest()
run=Path(sys.argv[1]).resolve();assert run.parent==ROOT/'.local/coreupgrade'and not run.exists();os.umask(0o077);run.mkdir(mode=0o700)
ram=Path(tempfile.mkdtemp(prefix='meshstrata-coreupgrade-',dir='/tmp'));ram.chmod(0o700)
owner=dict(purpose='independent cross-version offline upgrade and failure rollback acceptance',host_services_allowed=False,source_root=str(ROOT),created_utc=time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),ram_base=str(ram))
(run/'owner.json').write_text(json.dumps(owner,indent=2));(ram/'owner.json').write_text(json.dumps(owner,indent=2));(run/'ram-base').write_text(str(ram)+'\n')
resources=dict(root_free=shutil.disk_usage(ROOT).free,tmp_free=shutil.disk_usage('/tmp').free,meminfo={l.split(':')[0]:l.split(':')[1].strip()for l in Path('/proc/meminfo').read_text().splitlines()if l.startswith(('MemAvailable:','SwapFree:','MemTotal:'))},strategy='serial own init namespaces; old distro static trees readonly; new mutable etc/var/opt and transaction data in private retained /tmp RAM workspace; no large root-disk copy or build',minimum_tmp_free_reserve_bytes=128<<20)
assert resources['tmp_free']>384<<20,'insufficient safe RAM-filesystem workspace'
models={}
for model,parent,mark in [('q1b',ROOT/'.local/i04installjourney/run1','.ij-cgroup'),('b16',ROOT/'.local/b16service/run1','.b16s-cgroup'),('b17',ROOT/'.local/b17service/run1','.b17s-cgroup')]:
 for name in ('ubuntu','alpine'):
  root=parent/(name+'-root');cg=root/mark
  if not root.is_dir()or not cg.is_file():continue
  assert not Path(cg.read_text().strip()).exists(),'old source instance must be stopped'
  records={}
  for relative in ('etc/meshstrata-node/agent.json','etc/meshstrata-node/.meshstrata-installer','etc/meshstrata-controller/install-state.json','etc/meshstrata-controller/.meshstrata-controller-install','var/lib/meshstrata-node/identity/management-identity.json','var/lib/meshstrata-node/setup/material.json'):
   p=root/relative
   if p.is_file():records[relative]=sha(p)
  models[model+'-'+name]=dict(root=str(root),cgroup_absent=True,source_records_sha256=records,kind='formal Controller+Node services; executable copies reclaimed'if model=='b17'else'formal Node service with ordinary Controller fixture')
packages={}
for name,p in [('q1b',ROOT/'.local/i04-batch2-release/linux-amd64'),('b16',ROOT/'.local/b16rc-delivery/meshstrata-b16-local-rc1/roles/node')]:
 m=json.loads((p/'manifest.json').read_text());packages[name]=dict(directory=str(p),manifest_sha256=sha(p/'manifest.json'),signed_sums_sha256=sha(p/'SHA256SUMS'),version=m.get('version'),build_commit=m.get('build_commit'),source_digest=m.get('source_digest'),binary_sha256={n:m['files'][n]for n in ('meshstrata-controller','meshstrata-agent','mihomo')},binary_bytes={n:(p/n).stat().st_size for n in ('meshstrata-controller','meshstrata-agent','mihomo')})
(run/'resources.json').write_text(json.dumps(resources,indent=2));(run/'source-catalog.json').write_text(json.dumps(dict(models=models,packages=packages,selected=None,selection_requires_executable_handoff=True),indent=2));print('light upgrade preparation complete; old sources unchanged; private RAM workspace reserved; no services/copies/builds started')
