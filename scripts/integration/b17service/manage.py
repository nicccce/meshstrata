#!/usr/bin/env python3
"""One actual distro init at a time, dedicated root/cgroup/network."""
import argparse,contextlib,json,os,signal,subprocess,sys,time
from pathlib import Path
sys.dont_write_bytecode=True
from environment import ROOT,owned,target,command

def start(run,name):
 root=run/(name+'-root');assert(root/'.meshstrata-b17service').read_text()==name+'\n'
 for n in ('ubuntu','alpine'):
  try:target(run,n)
  except(FileNotFoundError,RuntimeError):pass
  else:raise AssertionError('serial platforms only; own init already running')
 with open(run/(name+'-boot.log'),'ab',buffering=0)as log:p=subprocess.Popen([str(Path(__file__).with_name('boot.sh')),str(root),name],stdout=log,stderr=log,start_new_session=True)
 (run/(name+'-boot-process.json')).write_text(json.dumps(dict(pid=p.pid,start=Path(f'/proc/{p.pid}/stat').read_text().split()[21])))
 end=time.monotonic()+35
 while time.monotonic()<end:
  try:
   pid,_=target(run,name);v=subprocess.run(command(run,name,*(['systemctl','--version']if name=='ubuntu'else['rc-service','--version'])),capture_output=True,timeout=3)
   if v.returncode==0:break
  except(FileNotFoundError,RuntimeError,subprocess.TimeoutExpired):pass
  assert p.poll()is None,'own boot exited; inspect own log';time.sleep(.2)
 else:raise RuntimeError('own boot bounded wait')
 assert os.readlink('/proc/self/ns/net')!=os.readlink(f'/proc/{pid}/ns/net')
 mounts=Path(f'/proc/{pid}/mountinfo').read_text().splitlines();ro=[]
 for part in ('usr','bin','sbin','lib','lib64'):
  if(root/part).is_symlink():continue
  records=[l.split()for l in mounts if l.split()[4]==str(root/part)or l.split()[4]=='/'+part]
  if records:assert 'ro'in records[-1][5].split(',');ro.append(part)
 assert 'usr'in ro
 proof=dict(result='pass',platform=name,pid=pid,init_version=v.stdout.decode(),static_trees_readonly=ro,own_network=True,serial_platform=True,os_release=Path('/proc',str(pid),'root/etc/os-release').read_text())
 (run/(name+'-environment-'+str(time.time_ns())+'.json')).write_text(json.dumps(proof,indent=2)+'\n');print(name+' own actual init started with read-only shared OS',flush=True)

def stop(run,name):
 try:pid,root=target(run,name)
 except(FileNotFoundError,RuntimeError):return
 checks={}
 for svc in ('meshstrata-node','meshstrata-controller'):
  argv=['systemctl','stop',svc]if name=='ubuntu'else['rc-service',svc,'stop'];p=subprocess.run(command(run,name,*argv),capture_output=True,timeout=40);checks[svc]=p.returncode
 live=[]
 for p in Path('/proc').iterdir():
  if not p.name.isdigit():continue
  try:
   if Path(os.readlink(p/'root'))==root and any(s in os.readlink(p/'exe')for s in ('meshstrata-','/mihomo')):live.append(p.name)
  except OSError:pass
 assert not live,'owned product survived normal stop';os.kill(pid,signal.SIGKILL)
 cg=Path((root/'.b17s-cgroup').read_text().strip());assert cg.parent==Path('/sys/fs/cgroup')and cg.name.startswith('meshstrata-b17s-'+run.name+'-'+name+'-')
 for _ in range(200):
  if not any(p.read_text().strip()for p in cg.rglob('cgroup.procs')):break
  time.sleep(.05)
 else:raise RuntimeError('own cgroup not empty')
 for p in sorted((p for p in cg.rglob('*')if p.is_dir()),key=lambda p:len(p.parts),reverse=True):p.rmdir()
 cg.rmdir();(run/(name+'-teardown-'+str(time.time_ns())+'.json')).write_text(json.dumps(dict(result='pass',normal_stop_status=checks,own_products_absent=True,own_cgroup_removed=True),indent=2)+'\n');print(name+' own init/services stopped, cgroup removed',flush=True)
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('action',choices=['start','stop']);p.add_argument('run',type=Path);p.add_argument('platform',choices=['ubuntu','alpine']);a=p.parse_args();run=owned(a.run)
 if a.action=='start':
  try:start(run,a.platform)
  except BaseException:
   with contextlib.suppress(Exception):stop(run,a.platform)
   raise
 else:stop(run,a.platform)
