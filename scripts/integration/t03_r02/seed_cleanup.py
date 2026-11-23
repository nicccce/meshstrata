#!/usr/bin/env python3
"""Verify and remove only the recorded immutable-artifact seed, after all cases."""
import json,pathlib,re,sys
from preflight import ROOT,ART,COMMIT,ssh,write
seed_file=ROOT/'.local/t03-r02-artifact-seed.json';seed=json.loads(seed_file.read_text());assert seed['commit']==COMMIT
remote=seed['remote'];assert re.fullmatch(r'/root/ms-t03-r02-\d{8}-\d{6}-artifacts',remote)
assert all(e.get('cleanup')=='audited_and_removed' for e in json.loads((ROOT/'.local/t03-r02-index.json').read_text()))
local=pathlib.Path(seed['source_case_root']);summary=[]
for i in range(2):
 program="""import pathlib,os,json
root=pathlib.Path(REMOTE)
files=sorted(p.name for p in root.iterdir());assert files==EXPECTED
assert all(p.is_file() and not p.is_symlink() for p in root.iterdir())
for proc in pathlib.Path('/proc').iterdir():
 if not proc.name.isdigit():continue
 try:exe=os.readlink(proc/'exe')
 except OSError:continue
 assert not exe.startswith(str(root)+'/')
assert not any(str(root) in line for line in pathlib.Path('/proc/net/unix').read_text().splitlines())
print(json.dumps(dict(only_fixed_files=True,owned_executables_absent=True,owned_sockets_absent=True)))
""".replace('REMOTE',repr(remote)).replace('EXPECTED',repr(sorted(p.name for p in ART.iterdir() if p.is_file())))
 p=ssh(i,'PYTHONDONTWRITEBYTECODE=1 python3 -',program.encode());write(local/('seed-final-audit-%d.json'%i),p.stdout);assert p.returncode==0
 p=ssh(i,'cd '+remote+' && sha256sum -c SHA256SUMS');write(local/('seed-final-hashes-%d.txt'%i),p.stdout+p.stderr);assert p.returncode==0 and p.stdout.count(b': OK')==9
 p=ssh(i,'rm -rf -- '+remote+' && test ! -e '+remote);assert p.returncode==0
 summary.append(dict(host='AB'[i],artifact_sha256_checks=9,only_fixed_files=True,run_executables_absent=True,run_sockets_absent=True,owned_seed_removed=True))
write(local/'artifact-seed-cleanup.json',summary);seed['removed']=True;write(seed_file,seed);print(json.dumps(summary))
