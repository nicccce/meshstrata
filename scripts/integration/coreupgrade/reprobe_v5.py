#!/usr/bin/env python3
"""Minimal frozen-v5 preflight reproducer; never starts/reinstalls a Node."""
import argparse,json,os,subprocess,sys
from pathlib import Path
sys.dont_write_bytecode=True
from environment import ROOT,owned,target,command
from checks import critical_files,role_processes,sha
from static_v5 import review,PINS
p=argparse.ArgumentParser();p.add_argument('run',type=Path);p.add_argument('case');p.add_argument('--output',required=True,type=Path);a=p.parse_args();run,ram=owned(a.run);_,root,meta=target(run,a.case);out=a.output.resolve();assert out.parent==run and not out.exists();os.umask(0o077);out.mkdir(mode=0o700)
h,signature=review(run,out,run/'reviewed-handoff-v5-observed.json');dest=root/'upgrade/static-v5'
for f in Path(h['addon_directory']).iterdir():assert sha(dest/f.name)==sha(f)
mapping={str(Path(h['addon_directory'])/'upgrade.sh'):'/upgrade/static-v5/upgrade.sh',h['public_key']:'/upgrade/static-v5/review-key.pub',h['profiles']['old']['root']:'/packages/rc4',h['profiles']['new']['root']:'/packages/b16'}
argv=[mapping.get(v,v)for v in h['commands']['preflight']]+['--work-dir','/var/lib/msu-a1']
# Alpine default runlevel may start the enabled old service during boot. Stop
# it normally before this structural pre-health refusal probe, so background
# startup key rotation cannot be mistaken for tool writes.
stop=['systemctl','stop','meshstrata-node']if meta['platform']=='ubuntu'else['rc-service','meshstrata-node','stop']
q=subprocess.run(command(run,a.case,*stop),capture_output=True,timeout=45);assert q.returncode==0
before=critical_files(run,a.case);procs=role_processes(run,a.case,'node');assert not procs
v=subprocess.run(command(run,a.case,*argv),capture_output=True,timeout=180)
(out/'stdout').write_bytes(v.stdout);(out/'stderr').write_bytes(v.stderr)
try:error=json.loads(v.stderr).get('error')
except ValueError:error='non-json private error'
assert critical_files(run,a.case)==before and role_processes(run,a.case,'node')==procs;assert not(root/'etc/meshstrata-node/.core-upgrade').exists()
expected={'ubuntu':'UNSAFE_FILE /etc/os-release','alpine':'UNEXPECTED_GROUP_MEMBERSHIP'}[meta['platform']]
r=dict(status='reproduced_product_blocker'if v.returncode!=0 and error==expected else'unexpected_result',candidate_pins=PINS,argv=argv,exit_status=v.returncode,error=error,managed_files_and_processes_unchanged=True,journal_absent=True,expected_first_error=expected,service_normally_stopped_before_structural_probe=True,boundary='frozen reviewed original entry; normal service stop before snapshot; no start/reinstall/upgrade or managed file modification by preflight; target validation rejection precedes health check')
(out/'result.json').write_text(json.dumps(r,indent=2));print(json.dumps({k:r[k]for k in('status','exit_status','error')}));sys.exit(0 if r['status']=='reproduced_product_blocker'else 1)
