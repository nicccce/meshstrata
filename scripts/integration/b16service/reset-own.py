#!/usr/bin/env python3
"""Reset ONLY stopped own first-attempt roots; preserve private failed state."""
import json,shutil,sys
from pathlib import Path
sys.dont_write_bytecode=True
from environment import ROOT,owned
from support import sha
run=owned(Path(sys.argv[1]));assert not(run/'fixture-reset.json').exists(),'initial own reset already completed; refuse repeated reset';assert json.loads((run/'test1/result.json').read_text())['result']=='fail';keep=run/'preserved-test1-install';keep.mkdir(mode=0o700,exist_ok=True);h=json.loads((run/'candidate.json').read_text());pkg=Path(h['node_package']);proof={}
for name in ('ubuntu','alpine'):
 root=run/(name+'-root');cg=root/'.b16s-cgroup';assert not Path(cg.read_text().strip()).exists();dst=keep/name;dst.mkdir(mode=0o700,exist_ok=True)
 proof[name]={}
 for relative in ['etc/meshstrata-node','var/lib/meshstrata-node','etc/systemd/system/meshstrata-node.service','etc/init.d/meshstrata-node']:
  path=root/relative
  if path.exists():target=dst/relative;target.parent.mkdir(parents=True,exist_ok=True);path.rename(target)
 for relative in ['etc/systemd/system/multi-user.target.wants/meshstrata-node.service','etc/runlevels/default/meshstrata-node']:
  path=root/relative
  if path.is_symlink():proof[name][relative]=str(path.readlink());path.unlink()
 path=root/'opt/meshstrata-node'
 if path.exists():
  assert all(f.name in ('meshstrata-agent','meshstrata-controller','mihomo','.meshstrata-installer')for f in path.iterdir());proof[name]['discarded_reconstructible_binary_sha256']={f.name:sha(f)for f in path.iterdir()if f.is_file()and not f.name.startswith('.')};assert all(sha(f)==sha(pkg/f.name)for f in path.iterdir()if f.is_file()and not f.name.startswith('.'));shutil.copyfile(path/'.meshstrata-installer',dst/'opt-installer-marker.json');shutil.rmtree(path)
 for db in ('passwd','group','shadow','gshadow'):
  path=root/'etc'/db
  if path.exists():path.write_bytes(b''.join(line for line in path.read_bytes().splitlines(keepends=True)if not line.startswith(b'meshstrata-node:')))
(run/'fixture-reset.json').write_text(json.dumps(proof,indent=2)+'\n');print('stopped own first-attempt installation state preserved; only reconstructible signed-binary copies removed, clean own roots reset')
