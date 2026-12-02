#!/usr/bin/env python3
"""Start only a prepared product-empty Alpine case, then run first acceptance once."""
import pathlib,sys,json,subprocess,time,os
sys.dont_write_bytecode=True
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[3]/'scripts/integration/coredeploy'))
from environment import ROOT,owned,target,case,command
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent))
from first_support import Instance
run,ram=owned(pathlib.Path(sys.argv[1]));name=sys.argv[2];out_name=sys.argv[3];meta,root=case(run,name);assert name.startswith('alpine-openrc-first')and meta['platform']=='alpine';assert not(root/'etc/meshstrata-controller').exists()and not(root/'etc/meshstrata-node').exists();assert not(ram/out_name).exists();assert(ram/out_name).parent==ram;assert(run/(name+'-clean-prepare.json')).exists()
for other in(run/'cases').glob('*.json'):
 if other.stem==name:continue
 try:target(run,other.stem)
 except(FileNotFoundError,RuntimeError):pass
 else:raise AssertionError('own cases must be serial')
try:pid,_,_=target(run,name);proc=None
except(FileNotFoundError,RuntimeError):
 with(ram/(name+'-boot.log')).open('ab',buffering=0)as log:proc=subprocess.Popen([str(pathlib.Path(__file__).with_name('first_boot.sh')),str(root),str(run),name,'alpine'],stdout=log,stderr=log,start_new_session=True)
end=time.monotonic()+40
while time.monotonic()<end:
 try:
  pid,_,_=target(run,name);live=pathlib.Path('/proc')/str(pid)/'root';level=(live/'run/openrc/softlevel').read_text().strip();starting=live/'run/openrc/starting';pending=list(starting.iterdir())if starting.exists()else[]
  if level=='default'and not pending:
   v=Instance(run,name,ram).cli('rc-service','--version',check=False,timeout=3)
   if v.returncode==0:break
 except(FileNotFoundError,RuntimeError,subprocess.TimeoutExpired):pass
 if proc:assert proc.poll()is None,'own native boot exited'
 time.sleep(.2)
else:raise RuntimeError('bounded native default-level wait')
assert os.readlink('/proc/self/ns/net')!=os.readlink('/proc/'+str(pid)+'/ns/net');hfile=run/(name+'-handoff.json')
if not hfile.exists():hfile.write_bytes((ROOT/'.local/core-egress-deploy-handoff.json').read_bytes())
(run/(name+'-boot-proof.json')).write_text(json.dumps(dict(default_runlevel=level,private_network=True,init_pid=pid,openrc_version=v.stdout.decode(),os_release=(live/'etc/os-release').read_text(),starting_absent_is_valid_for_no_enabled_services=not starting.exists()),indent=2));print('product-empty native Alpine default runlevel ready; actual first acceptance starts',flush=True)
result=subprocess.run(['nsenter','--target',str(pid),'--net','python3','-B',str(pathlib.Path(__file__).with_name('first.py')),str(run),name,out_name]);raise SystemExit(result.returncode)
