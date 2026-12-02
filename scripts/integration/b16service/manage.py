#!/usr/bin/env python3
import argparse,contextlib,json,os,signal,subprocess,sys,time
from pathlib import Path
sys.dont_write_bytecode=True
from environment import owned,target,command

def start(run,resume=False):
 for name in ('ubuntu','alpine'):
  root=run/(name+'-root')
  if not resume:assert not (root/'etc/meshstrata-node').exists()
  else:
   assert (root/'etc/meshstrata-node/.meshstrata-installer').is_file(),'resume only this own installer state'
  try:target(run,name)
  except (FileNotFoundError,RuntimeError):pass
  else:raise RuntimeError('own init already running; refusing duplicate boot')
  argv=[str(Path(__file__).with_name('boot.sh')),str(root),name]
  if name=='alpine':argv.append(str(target(run,'ubuntu')[0]))
  with open(run/(name+'-boot.log'),'ab',buffering=0) as log:
   process=subprocess.Popen(argv,stdout=log,stderr=log,start_new_session=True)
  (run/(name+'-boot-process.json')).write_text(json.dumps(dict(pid=process.pid,start=Path(f'/proc/{process.pid}/stat').read_text().split()[21])))
  end=time.monotonic()+35
  while time.monotonic()<end:
   try:
    pid,_=target(run,name)
    probe=subprocess.run(command(run,name,*(['systemctl','--version'] if name=='ubuntu' else ['rc-service','--version'])),capture_output=True,timeout=3)
    if probe.returncode==0:break
   except (FileNotFoundError,RuntimeError,subprocess.TimeoutExpired):pass
   assert process.poll() is None,'isolated boot exited; inspect own boot log'
   time.sleep(.2)
  else:raise RuntimeError('own init bounded startup expired')
  print(name+' own init started',flush=True)
 assert os.readlink(f'/proc/{target(run,"ubuntu")[0]}/ns/net')==os.readlink(f'/proc/{target(run,"alpine")[0]}/ns/net')
 assert os.readlink('/proc/self/ns/net')!=os.readlink(f'/proc/{target(run,"ubuntu")[0]}/ns/net')
 evidence={}
 for name in ('ubuntu','alpine'):
  pid,root=target(run,name)
  if not resume:assert subprocess.run(command(run,name,'/bin/sh','-c','test ! -e /etc/meshstrata-node && test ! -e /var/lib/meshstrata-node && ! id meshstrata-node'),capture_output=True).returncode==0
  openssl=subprocess.run(command(run,name,'/bin/sh','-c','command -v openssl'),capture_output=True).returncode==0
  if name=='alpine':assert not openssl
  init=subprocess.run(command(run,name,*(['systemctl','--version'] if name=='ubuntu' else ['rc-service','--version'])),capture_output=True,check=True).stdout.decode()
  evidence[name]=dict(os_release=(root/'etc/os-release').read_text(),init_version=init,pid=pid,namespace_pid1_verified=True,clean_node_paths_and_account=not resume,own_state_recovery=resume,openssl_present=openssl,network_namespace=os.readlink(f'/proc/{pid}/ns/net'))
 (run/('environment-resumed.json' if resume else 'environment-running.json')).write_text(json.dumps(evidence,indent=2)+'\n')

def stop(run):
 checks=[]
 for name in ('alpine','ubuntu'):
  try:pid,root=target(run,name)
  except (FileNotFoundError,RuntimeError):continue
  # Normal product stop is attempted before stopping this namespace PID1.
  svc=['systemctl','stop','meshstrata-node'] if name=='ubuntu' else ['rc-service','meshstrata-node','stop']
  subprocess.run(command(run,name,*svc),capture_output=True,timeout=35)
  surviving=[];net=os.readlink(f'/proc/{pid}/ns/net')
  for entry in Path('/proc').iterdir():
   if not entry.name.isdigit():continue
   try:
    exe=os.readlink(entry/'exe');procroot=Path(os.readlink(entry/'root'))
    if procroot==root and ('meshstrata-' in exe or '/mihomo' in exe):surviving.append(entry.name)
   except OSError:pass
  assert not surviving,'owned product process survived normal service stop'
  os.kill(pid,signal.SIGKILL)
  checks.append(dict(platform=name,normal_product_stop=True,init_stopped=True))
 for name in ('alpine','ubuntu'):
  root=run/(name+'-root');marker=root/'.b16s-cgroup'
  if not marker.exists():continue
  cg=Path(marker.read_text().strip());assert cg.parent==Path('/sys/fs/cgroup') and cg.name.startswith('meshstrata-b16s-'+run.name+'-'+name+'-')
  if not cg.exists():continue
  for _ in range(200):
   if not any(p.read_text().strip() for p in cg.rglob('cgroup.procs')):break
   time.sleep(.05)
  else:raise RuntimeError('own cgroup not empty after shutdown')
  for path in sorted((p for p in cg.rglob('*') if p.is_dir()),key=lambda p:len(p.parts),reverse=True):path.rmdir()
  cg.rmdir()
 (run/'teardown.json').write_text(json.dumps(dict(result='pass',checks=checks,only_owned_cgroups=True,old_roots_preserved=True),indent=2)+'\n')
 print('all own namespace services/init stopped; empty own cgroups removed')

if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('action',choices=['start','stop']);p.add_argument('run',type=Path);p.add_argument('--resume',action='store_true');a=p.parse_args();run=owned(a.run)
 if a.action=='start':
  try:start(run,a.resume)
  except BaseException:
   with contextlib.suppress(Exception):stop(run)
   raise
 else:stop(run)
