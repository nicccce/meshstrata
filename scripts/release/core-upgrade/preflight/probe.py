#!/usr/bin/env python3
"""Actual original service + signed preflight only on owned controlled restore."""
import argparse,hashlib,json,os,subprocess,sys,time
from pathlib import Path
sys.dont_write_bytecode=True
from environment import ROOT,owned,target,command,resources
p=argparse.ArgumentParser();p.add_argument('run',type=Path);p.add_argument('case');p.add_argument('--label',default='probe');a=p.parse_args();run,ram=owned(a.run);_,root,meta=target(run,a.case);assert a.label.replace('-','').isalnum();out=run/(a.case+'-'+a.label);assert not out.exists();out.mkdir(mode=0o700)
h=json.loads((ROOT/'.local/core-upgrade-handoff.json').read_text());assert h['archive_sha256']==meta['candidate_archive_sha256']
assert Path((root/'.producer-addon-path').read_text().strip())==Path(h['addon_directory'])
def sha(p):
 with Path(p).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def record(p):
 s=p.stat();return dict(sha256=sha(p),uid=s.st_uid,gid=s.st_gid,mode=oct(s.st_mode&0o777))
def managed():
 d={}
 for folder in ['etc/meshstrata-node','opt/meshstrata-node']:
  for p in (root/folder).rglob('*'):
   if p.is_file() and not p.is_symlink():d[str(p.relative_to(root))]=record(p)
 for n in ['identity/management-identity.json','setup/material.json','runtime/checkpoint.key','runtime/api.key']:
  p=root/'var/lib/meshstrata-node'/n;d[str(p.relative_to(root))]=record(p)
 p=root/('etc/systemd/system/meshstrata-node.service' if meta['platform']=='ubuntu' else 'etc/init.d/meshstrata-node');d[str(p.relative_to(root))]=record(p)
 d['state_owner_xattr_sha256']=hashlib.sha256(os.getxattr(root/'var/lib/meshstrata-node','user.meshstrata.node-install')).hexdigest();return d
def execute(*args,timeout=180):return subprocess.run(command(run,a.case,*args),capture_output=True,timeout=timeout)
start=time.monotonic();result={'candidate_archive_sha256':h['archive_sha256'],'tool_sha256':h['tool_sha256'],'case':a.case,'scope':'controlled cold original RC4 Node restore on new own root; original records retained; ordinary old service start and signed preflight only; no upgrade/backup/restore/rollback action'}
svc=['systemctl','start','meshstrata-node'] if meta['platform']=='ubuntu' else ['rc-service','meshstrata-node','start']
v=execute(*svc,timeout=90);(out/'service-start.stdout').write_bytes(v.stdout);(out/'service-start.stderr').write_bytes(v.stderr);result['old_service_start_exit']=v.returncode
mapping={str(Path(h['addon_directory'])/'upgrade.sh'):'/upgrade/candidate/upgrade.sh',h['public_key']:'/upgrade/candidate/review-key.pub',h['profiles']['old']['root']:'/packages/rc4',h['profiles']['new']['root']:'/packages/b16'}
argv=[mapping.get(x,x) for x in h['commands']['preflight']]+['--work-dir','/var/lib/msu-pf6']
# Wait for the actual original Agent health socket; failures remain evidence.
deadline=time.monotonic()+30
while time.monotonic()<deadline:
 health=execute('/opt/meshstrata-node/meshstrata-agent','healthcheck','-config','/etc/meshstrata-node/agent.json',timeout=10)
 if health.returncode==0:break
 time.sleep(.25)
before=managed();v=execute(*argv);(out/'preflight.stdout').write_bytes(v.stdout);(out/'preflight.stderr').write_bytes(v.stderr);after=managed()
result.update(exit_status=v.returncode,actual_argv=argv,managed_approval_identity_material_key_bytes_unchanged=before==after,journal_absent=not(root/'etc/meshstrata-node/.core-upgrade').exists(),work_dir_absent=not(root/'var/lib/msu-pf6').exists(),original_os_release_link=str((root/'etc/os-release').readlink()),original_node_group=[l for l in (root/'etc/group').read_text().splitlines() if l.startswith('meshstrata-node:')],actual_old_health_exit=health.returncode,seconds=round(time.monotonic()-start,3),resources=resources(run))
try:result['receipt']=json.loads(v.stdout) if v.returncode==0 else json.loads(v.stderr)
except ValueError:result['receipt']={'non_json_error':True}
result['result']='pass' if v.returncode==0 and result['receipt'].get('status')=='upgrade_preflight_ok' and before==after and result['journal_absent'] and result['work_dir_absent'] else 'next_breakpoint'
(out/'before.json').write_text(json.dumps(before,indent=2));(out/'after.json').write_text(json.dumps(after,indent=2));(out/'result.json').write_text(json.dumps(result,indent=2));print(json.dumps({k:result[k]for k in ['result','exit_status','old_service_start_exit','actual_old_health_exit','seconds']}));print(json.dumps(result['receipt']));sys.exit(0 if result['result']=='pass' else 1)
