#!/usr/bin/env python3
import argparse,json,os,signal,subprocess,time,contextlib,sys
from pathlib import Path
sys.dont_write_bytecode=True
from environment import ROOT,owned,target,command,budget
p=argparse.ArgumentParser();p.add_argument('action',choices=['start','stop','wire','probe']);p.add_argument('run',type=Path);p.add_argument('side',nargs='?',choices=['server','client']);a=p.parse_args();run,ram=owned(a.run)
def net(side,*args):
 pid,_=target(run,side);return ['nsenter','--target',str(pid),'--net','--',*args]
def call(argv):return subprocess.run(argv,capture_output=True,check=True,timeout=15)
if a.action=='start':
 assert a.side;budget(run);assert not(run/(a.side+'-cgroup')).exists();log=open(run/(a.side+'-boot.log'),'ab',buffering=0);proc=subprocess.Popen([str(Path(__file__).with_name('boot.sh')),str(run),a.side],stdout=log,stderr=log,start_new_session=True);end=time.monotonic()+20
 while time.monotonic()<end:
  try:pid,cg=target(run,a.side);break
  except(FileNotFoundError,RuntimeError):assert proc.poll()is None,'private namespace boot exited';time.sleep(.1)
 else:raise RuntimeError('private namespace boot deadline')
 assert os.readlink('/proc/self/ns/net')!=os.readlink(f'/proc/{pid}/ns/net');print('own '+a.side+' namespace ready')
elif a.action=='wire':
 cp,_=target(run,'client');sp,_=target(run,'server');assert os.readlink(f'/proc/{cp}/ns/net')!=os.readlink(f'/proc/{sp}/ns/net')
 for cmd in [net('server','ip','link','add','dns-s0','type','veth','peer','name','dns-c0','netns',str(cp)),net('server','ip','addr','add','10.86.10.1/24','dev','dns-s0'),net('server','ip','link','set','dns-s0','up'),net('client','ip','addr','add','10.86.10.10/24','dev','dns-c0'),net('client','ip','link','set','dns-c0','up'),net('client','ip','route','add','default','via','10.86.10.1','dev','dns-c0'),net('server','ip','route','add','unreachable','default')]:call(cmd)
 for n in(20,30,53,54,55,56,57,80,90):call(net('server','ip','addr','add','10.86.10.'+str(n)+'/32','dev','lo'))
 (run/'network.json').write_text(json.dumps(dict(server='10.86.10.1',client='10.86.10.10',proxy_nodes=['10.86.10.20','10.86.10.30'],dns=['10.86.10.53','10.86.10.54','10.86.10.55','10.86.10.56','10.86.10.57'],origin='10.86.10.80',cover='10.86.10.90',external_route='server unreachable default; no host network link'),indent=2));print('only two private namespaces connected; controlled aliases and unreachable external route')
elif a.action=='probe':
 script="import os,fcntl,struct,json; f=os.open('/dev/net/tun',os.O_RDWR); r=fcntl.ioctl(f,0x400454ca,struct.pack('16sH',b'dns-probe0',0x1001)); print(json.dumps({'tun_create':True,'interface':r[:16].split(bytes([0]))[0].decode()})); os.close(f)"
 q=subprocess.run(command(run,'client','python3','-B','-c',script),capture_output=True,timeout=15);(run/'tun-probe.stdout').write_bytes(q.stdout);(run/'tun-probe.stderr').write_bytes(q.stderr);r=dict(exit_status=q.returncode,tun_available=q.returncode==0,scope='private client mount/network only; temporary interface closes with FD; host /dev not changed');(run/'tun-probe.json').write_text(json.dumps(r,indent=2));print(json.dumps(r))
else:
 assert a.side
 try:pid,cg=target(run,a.side)
 except(FileNotFoundError,RuntimeError):print('own namespace already stopped');sys.exit(0)
 os.kill(pid,signal.SIGTERM)
 for _ in range(100):
  if not any(p.read_text().strip()for p in cg.rglob('cgroup.procs')):break
  time.sleep(.05)
 else:os.kill(pid,signal.SIGKILL);time.sleep(.2)
 assert not any(p.read_text().strip()for p in cg.rglob('cgroup.procs'))
 for d in sorted((p for p in cg.rglob('*')if p.is_dir()),key=lambda p:len(p.parts),reverse=True):d.rmdir()
 cg.rmdir();(run/(a.side+'-stopped.json')).write_text(json.dumps(dict(all_private_pid_children_stopped=True,cgroup_removed=True)));print('own '+a.side+' namespace stopped')
