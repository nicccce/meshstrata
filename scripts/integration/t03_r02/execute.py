#!/usr/bin/env python3
"""One attempt per independent case; audit even blocked/failed branches."""
import argparse,datetime,hashlib,json,os,pathlib,subprocess,sys
from preflight import ROOT,COMMIT,write
CASES=[('r01-observe',1,'observe','expanded'),('r02-observe',0,'observe','expanded'),('r03-correct',1,'correct-first','expanded'),('r04-correct',0,'correct-first','expanded'),('r05-sequence',1,'sequence','expanded'),('r06-sequence',0,'sequence','expanded'),('r07-restart',1,'restart','expanded'),('r08-restart',0,'restart','expanded'),('r09-history-original',0,'history','original'),('r10-history-expanded',0,'history','expanded'),('r11-history-expanded',1,'history','expanded'),('r12-sharing',0,'sharing','expanded'),('r13-sharing',1,'sharing','expanded')]
p=argparse.ArgumentParser();p.add_argument('--start',type=int,default=1);p.add_argument('--end',type=int,default=13);p.add_argument('--first-root');a=p.parse_args();assert 1<=a.start<=a.end<=13
os.umask(0o077);here=pathlib.Path(__file__).parent.resolve();env=dict(os.environ,MESHSTRATA_PRODUCT_COMMIT=COMMIT,PYTHONDONTWRITEBYTECODE='1')
index=ROOT/'.local/t03-r02-index.json';entries=json.loads(index.read_text()) if index.exists() else []
def command(script,*args,root=None):
 r=subprocess.run([sys.executable,str(here/script),*map(str,args)],env=env,capture_output=True)
 if root:write(root/(script+'.driver.log'),r.stdout+r.stderr)
 return r
for number,(phase,ci,scenario,layout) in enumerate(CASES,1):
 if not a.start<=number<=a.end:continue
 assert not any(e['phase']==phase for e in entries),'refuse repeated case'
 if number==a.start and a.first_root:root=pathlib.Path(a.first_root)
 else:
  out=command('preflight.py');value=json.loads(out.stdout);root=pathlib.Path(value['private_root'])
 entry=dict(phase=phase,root=str(root),controller='AB'[ci],scenario=scenario,layout=layout,result='not_run',started=datetime.datetime.now(datetime.timezone.utc).isoformat());entries.append(entry);write(index,entries)
 write(root/'case-plan.json',entry)
 print(phase,'fresh preflight',flush=True)
 assert all(x['ssh_exit']==0 for x in json.loads((root/'preflight.json').read_text())),'SSH unavailable'
 assert command('host_state.py',root,'before',root=root).returncode==0,'baseline failed'
 assert command('prepare.py',root,root=root).returncode==0,'prepare failed'
 extra=['--extra'] if scenario in ('history','sharing') else []
 network=command('network.py',root,'--layout',layout,*extra,root=root)
 if network.returncode:
  entry['result']='blocked';entry['reason']='network_precondition';print(phase,'network blocked',flush=True)
 else:
  print(phase,'product case running',flush=True)
  result=command('run.py',root,'--phase',phase,'--controller',ci,'--scenario',scenario,'--layout',layout,root=root)
  data=json.loads((root/phase/'result.json').read_text());entry['result']=data['result'];entry['runner_exit']=result.returncode
  for host in 'AB':
   clean=data.get('cleanup',{}).get(host,{})
   assert not clean.get('failed') and not clean.get('live_recorded_pids') and not clean.get('sockets') and all(v==0 for v in clean.get('stop_runtime_exits',[])),'cleanup incomplete'
 # Aggregate scan and collect only after every worker stopped, then preservation audit.
 assert command('collect.py',root,root=root).returncode==0,'aggregate scan/collect failed'
 if (root/phase/'result.json').exists():assert command('proofs.py',root,root=root).returncode==0,'safe evidence export failed'
 assert command('host_state.py',root,'after',root=root).returncode==0,'preservation snapshot failed'
 assert command('audit.py',root,'--remove-owned-root',root=root).returncode==0,'audit/root cleanup failed'
 entry['ended']=datetime.datetime.now(datetime.timezone.utc).isoformat();entry['cleanup']='audited_and_removed';write(index,entries)
 print(phase,entry['result'],'scanned/audited/removed',flush=True)
