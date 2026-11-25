#!/usr/bin/env python3
"""Read-only product verification and permissions audit for owned local evidence."""
import hashlib,json,os,pathlib,stat,subprocess,sys
from preflight import ROOT,ART,COMMIT,record_stage,write
os.umask(0o077)
entries=json.loads((ROOT/'.local/t03-r06-index.json').read_text());assert len(entries)==2
first=pathlib.Path(entries[0]['root']);record_stage(first,'finalize.py')
assert subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT).decode().strip()=='5361b50f85a39bfc655533be56eefa6aa8aa970c'
assert subprocess.check_output(['git','branch','--show-current'],cwd=ROOT).decode().strip()=='codex/bootstrap-controller-agent'
assert all(e.get('cleanup')=='audited_and_removed' for e in entries)
for e in entries:
 for row in json.loads((pathlib.Path(e['root'])/'final-audit.json').read_text()):
  assert row['owned_root_removed'] and row['run_executables_absent'] and row['run_sockets_absent']
check=subprocess.run(['sha256sum','-c','SHA256SUMS'],cwd=ART,capture_output=True);assert check.returncode==0 and check.stdout.count(b': OK')==9
versions={}
for component in ('controller','agent'):
 value=json.loads(subprocess.check_output([str(ART/('meshstrata-'+component)),'version']));assert value['commit']==COMMIT and value['component']==component;versions[component]=value
assert (ART/'COMMIT').read_text().strip()==COMMIT
locked={'meshstrata-controller':'2c7def912c8d2858d47f4f89cc83e95a8de53ef9836f63b6205770572aa15e2d','meshstrata-agent':'2c024d31a75ed8a066a3532f322f53b1c031b3c2989b52a5b7bc5b8026497dae','mihomo':'19cbe7ba1523a92ed2d0a30716ea093de57db05b7844db23de2b9c21fd7a1afa'}
assert all(hashlib.sha256((ART/name).read_bytes()).hexdigest()==digest for name,digest in locked.items())
write(first/'final-local-artifact-verification.json',dict(product_commit=COMMIT,nine_sha256=True,versions=versions,binarySHA256=locked))
protected=json.loads((ROOT/'.local/t03-r06-original-sha256.json').read_text());assert all(hashlib.sha256((ROOT/path).read_bytes()).hexdigest()==digest for path,digest in protected.items())
selfcheck=subprocess.run([sys.executable,str(pathlib.Path(__file__).with_name('selfcheck.py'))],capture_output=True);write(first/'final-selfcheck.log',selfcheck.stdout+selfcheck.stderr);assert selfcheck.returncode==0
rows=[]
preparation_runs=json.loads((ROOT/'.local/t03-r06-tool-preparation/preparation-runs.json').read_text())
failed_roots=[pathlib.Path(e['root']) for e in preparation_runs if any(e['sshExits'])]
for root in [*[pathlib.Path(e['root']) for e in entries],*failed_roots,ROOT/'.local/t03-r06-tool-preparation']:
 assert root.is_relative_to(ROOT/'.local') and not root.is_symlink()
 for p in [root,*root.rglob('*')]:
  assert not p.is_symlink(),'unexpected evidence symlink'
  if p.is_file():p.chmod(0o600)
  elif p.is_dir():p.chmod(0o700)
  else:raise AssertionError('unexpected local evidence file type')
 files=[p for p in root.rglob('*') if p.is_file()];dirs=[root,*[p for p in root.rglob('*') if p.is_dir()]]
 assert all(stat.S_IMODE(p.stat().st_mode)==0o600 for p in files)
 assert all(stat.S_IMODE(p.stat().st_mode)==0o700 for p in dirs)
 rows.append(dict(root=str(root),files=len(files),directories=len(dirs),allFiles0600=True,allDirectories0700=True))
write(first/'private-permissions-audit.json',dict(roots=rows,protectedFiles=len(protected),protectedSHA256Unchanged=True))
print(json.dumps(dict(cases=len(entries),nineLocalSHA256=True,fullCLIVersions=True,protectedFiles=len(protected),privatePermissions=True,selfcheck=True)))
