#!/usr/bin/env python3
import argparse,contextlib,json,os,signal,subprocess,sys,time
from pathlib import Path
sys.dont_write_bytecode=True
from environment import ROOT,owned,case,target,command,resources
p=argparse.ArgumentParser();p.add_argument('action',choices=['start','stop']);p.add_argument('run',type=Path);p.add_argument('case');a=p.parse_args();run,ram=owned(a.run);meta,root=case(run,a.case)
def stop():
 try:pid,root,_=target(run,a.case)
 except(FileNotFoundError,RuntimeError):return
 checks={}
 for svc in ('meshstrata-node','meshstrata-controller'):
  argv=['systemctl','stop',svc]if meta['platform']=='ubuntu'else['rc-service',svc,'stop'];v=subprocess.run(command(run,a.case,*argv),capture_output=True,timeout=45);checks[svc]=v.returncode
 live=[]
 for entry in Path('/proc').iterdir():
  if not entry.name.isdigit():continue
  try:
   if Path(os.readlink(entry/'root'))==root and Path(os.readlink(entry/'exe')).name in ('meshstrata-agent','meshstrata-controller','mihomo'):live.append(entry.name)
  except OSError:pass
 assert not live,'own product process survives normal stop; preserve and inspect'
 os.kill(pid,signal.SIGKILL);cg=Path((root/'.cu-cgroup').read_text().strip())
 for _ in range(200):
  if not any(p.read_text().strip()for p in cg.rglob('cgroup.procs')):break
  time.sleep(.05)
 else:raise RuntimeError('own cgroup remains populated')
 for d in sorted((p for p in cg.rglob('*')if p.is_dir()),key=lambda p:len(p.parts),reverse=True):d.rmdir()
 cg.rmdir();(run/(a.case+'-teardown-'+str(time.time_ns())+'.json')).write_text(json.dumps(dict(result='pass',normal_stop_status=checks,own_init_stopped=True,own_cgroup_removed=True,retained_RAM_root=str(root)),indent=2));print('only own services/init/cgroup stopped; RAM-backed user state retained')
if a.action=='stop':stop()
else:
 for f in(run/'cases').glob('*.json'):
  try:target(run,f.stem)
  except(FileNotFoundError,RuntimeError):pass
  else:raise AssertionError('serial own cases only')
 resources(run,anticipated=96<<20)
 with(run/(a.case+'-boot.log')).open('ab',buffering=0)as log:proc=subprocess.Popen([str(Path(__file__).with_name('boot.sh')),str(root),str(run),a.case,meta['platform']],stdout=log,stderr=log,start_new_session=True)
 try:
  end=time.monotonic()+35
  while time.monotonic()<end:
   try:
    pid,_,_=target(run,a.case);v=subprocess.run(command(run,a.case,*(['systemctl','--version']if meta['platform']=='ubuntu'else['rc-service','--version'])),capture_output=True,timeout=3)
    if v.returncode==0:break
   except(FileNotFoundError,RuntimeError,subprocess.TimeoutExpired):pass
   assert proc.poll()is None,'own boot exited';time.sleep(.2)
  else:raise RuntimeError('own init bounded wait expired')
  assert os.readlink('/proc/self/ns/net')!=os.readlink(f'/proc/{pid}/ns/net');proof=dict(result='pass',platform=meta['platform'],init_version=v.stdout.decode(),pid=pid,os_release=Path('/proc',str(pid),'root/etc/os-release').read_text(),resources=resources(run))
  (run/(a.case+'-environment-'+str(time.time_ns())+'.json')).write_text(json.dumps(proof,indent=2));print('own RAM-root actual init started; serial private network')
 except BaseException:
  with contextlib.suppress(Exception):stop()
  raise
