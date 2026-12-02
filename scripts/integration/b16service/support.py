"""Only own namespaces/services and bounded file inventories."""
import contextlib,hashlib,json,os,socket,stat,subprocess,time
from pathlib import Path
from environment import ROOT,target,command,owned
sha=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest()
def run_cmd(envrun,name,*argv,check=True,timeout=40):
 p=subprocess.run(command(envrun,name,*argv),capture_output=True,timeout=timeout)
 if check:assert p.returncode==0,'own root command refused: '+str(argv[0])
 return p
_last_start=time.monotonic()
def service(envrun,name,action):
 global _last_start
 if name=='ubuntu'and action in ('start','restart'):
  remaining=15.2-(time.monotonic()-_last_start)
  if remaining>0:time.sleep(remaining)
  _last_start=time.monotonic()
 argv=['systemctl',action,'meshstrata-node']if name=='ubuntu'else['rc-service','meshstrata-node',action]
 p=run_cmd(envrun,name,*argv,check=False)
 if p.returncode!=0:
  folder=envrun/('service-failure-'+str(time.time_ns()));folder.mkdir(mode=0o700)
  (folder/'stdout.txt').write_bytes(p.stdout);(folder/'stderr.txt').write_bytes(p.stderr)
  query=['systemctl','show','meshstrata-node','--property=Result,ActiveState,SubState,NRestarts,StartLimitBurst,StartLimitIntervalUSec,ExecMainCode,ExecMainStatus']if name=='ubuntu'else['rc-service','meshstrata-node','status']
  status=run_cmd(envrun,name,*query,check=False);(folder/'manager.txt').write_bytes(status.stdout+status.stderr)
  raise AssertionError('own service refused; private manager evidence retained')
 return p
def health(envrun,name):
 p=run_cmd(envrun,name,'/opt/meshstrata-node/meshstrata-agent','healthcheck','-config','/etc/meshstrata-node/agent.json',check=False,timeout=10)
 return json.loads(p.stdout)if p.returncode==0 else None
def wait(fn,timeout=35):
 end=time.monotonic()+timeout;last=None
 while time.monotonic()<end:
  try:
   value=fn()
   if value:return value
  except (OSError,AssertionError,ValueError)as e:last=type(e).__name__
  time.sleep(.12)
 raise RuntimeError('own service bounded wait expired: '+str(last))
def mount_cmd(envrun,name,*args):
 pid,root=target(envrun,name)
 return subprocess.run(['nsenter','--target',str(pid),'--mount',*map(str,args)],capture_output=True,check=True,timeout=15)
def mounted_logs(envrun,name):
 pid,root=target(envrun,name);return Path('/proc')/str(pid)/'root/var/lib/meshstrata-node/logs'
def inventory(path,component,file_bytes=5<<20,files=4,total_bytes=20<<20):
 entries=sorted(Path(path).glob(component+'.*.log'));sizes=[p.stat().st_size for p in entries]
 assert len(entries)<=files and sum(sizes)<=total_bytes and all(n<=file_bytes for n in sizes)
 for p in entries:
  assert p.stat().st_mode&0o777==0o600 and p.stat().st_nlink==1
  for line in p.read_bytes().splitlines():json.loads(line)
 if Path(path).exists():assert Path(path).stat().st_mode&0o777==0o700
 return dict(names=[p.name for p in entries],sizes=sizes,total=sum(sizes))
def pids(envrun,name):
 _,root=target(envrun,name);found=[]
 for p in Path('/proc').iterdir():
  if not p.name.isdigit():continue
  try:
   if Path(os.readlink(p/'root'))!=root:continue
   exe=os.readlink(p/'exe')
   if exe.startswith(str(root/'opt/meshstrata-node')+'/')and ('meshstrata-agent'in exe or exe.endswith('/mihomo')):found.append(int(p.name))
  except OSError:pass
 return found
def service_proof(envrun,name,package):
 _,root=target(envrun,name);binary={'meshstrata-agent':sha(Path(package)/'meshstrata-agent'),'mihomo':sha(Path(package)/'mihomo')};processes=[]
 for pid in wait(lambda:pids(envrun,name)):
  proc=Path('/proc')/str(pid);exe=os.readlink(proc/'exe');base=Path(exe).name
  assert sha(proc/'exe')==binary[base]
  fds={str(fd):os.readlink(proc/'fd'/str(fd))for fd in (1,2)};assert all(stat.S_ISCHR(os.stat(proc/'fd'/str(fd)).st_mode)and os.stat(proc/'fd'/str(fd)).st_rdev==os.makedev(1,3)for fd in (1,2)),'formal service duplicates stdout/stderr'
  processes.append(dict(pid=pid,executable=exe,sha256=sha(proc/'exe'),fd=fds,uid=int(next(l for l in(proc/'status').read_text().splitlines()if l.startswith('Uid:')).split()[1])))
 assert any(p['executable'].endswith('meshstrata-agent')for p in processes)
 path='etc/systemd/system/meshstrata-node.service'if name=='ubuntu'else'etc/init.d/meshstrata-node';template='meshstrata-node.service'if name=='ubuntu'else'meshstrata-node.openrc'
 assert sha(root/path)==sha(Path(package)/template)
 if name=='ubuntu':
  status=run_cmd(envrun,name,'systemctl','show','meshstrata-node','--property=ActiveState,SubState,User,Group,MainPID,FragmentPath,DropInPaths,StandardOutput,StandardError').stdout.decode();assert 'ActiveState=active'in status and 'User=meshstrata-node'in status and 'DropInPaths=\n'in status and 'StandardOutput=null'in status and 'StandardError=null'in status
 else:status=run_cmd(envrun,name,'rc-service','meshstrata-node','status').stdout.decode()
 if name=='alpine':assert run_cmd(envrun,name,'sh','-c','command -v openssl',check=False).returncode!=0
 return dict(processes=processes,service=status,template_sha256=sha(root/path),health=health(envrun,name),no_openssl=name=='alpine')
def log_volume(envrun,name,readonly=False):
 _,root=target(envrun,name);mountpoint=root/'var/lib/meshstrata-node/logs';mountpoint.mkdir(mode=0o700,exist_ok=True)
 uid=(root/'var/lib/meshstrata-node').stat().st_uid;gid=(root/'var/lib/meshstrata-node').stat().st_gid
 mount_cmd(envrun,name,'mount','-t','tmpfs','-o',f'size=65536,mode=0700,uid={uid},gid={gid}', 'b16-own-logs',mountpoint)
 path=mounted_logs(envrun,name);assert os.statvfs(path).f_blocks*os.statvfs(path).f_frsize==65536
 # Explicit filesystem-pressure fixture seed, distinct from production records.
 born=time.time_ns();seed=path/('agent.'+str(born)+'.log');record=json.dumps(dict(level='INFO',msg='B16 filesystem seed',fixture_padding='x'*4000),separators=(',',':')).encode();assert len(record)<4095
 seed.write_bytes(record+b' '*(4095-len(record))+b'\n');seed.chmod(0o600);os.chown(seed,uid,gid)
 filler=path/'b16-pressure.fixture';amount=0
 with filler.open('wb',buffering=0)as f:
  while True:
   try:amount+=f.write(b'X'*4096)
   except OSError as exc:
    import errno
    assert exc.errno==errno.ENOSPC;break
 assert os.statvfs(path).f_bavail==0 and amount<=65536
 return dict(path=path,seed=seed,filler=filler,fixture_bytes=amount,uid=uid,gid=gid,mountpoint=mountpoint)
def unmount_logs(envrun,name):
 _,root=target(envrun,name);mount_cmd(envrun,name,'umount',root/'var/lib/meshstrata-node/logs')

def log_mounts(pid):
 rows=[]
 for line in Path('/proc',str(pid),'mountinfo').read_text().splitlines():
  fields=line.split()
  if fields[4].endswith('/var/lib/meshstrata-node/logs'):
   dash=fields.index('-');rows.append(dict(mountpoint=fields[4],options=fields[5],fstype=fields[dash+1],device=fields[2]))
 return rows

def restore_log_rw(envrun,name,mountpoint):
 # systemd clones the mount flags when its private unit namespace starts. Restore
 # the explicit test volume there too; ProtectSystem and all other mounts stay.
 mount_cmd(envrun,name,'mount','-o','remount,rw',mountpoint)
 evidence=[]
 for pid in pids(envrun,name):
  rows=log_mounts(pid)
  assert rows and all(r['fstype']=='tmpfs'for r in rows)
  if any('ro'in r['options'].split(',')for r in rows):
   init,_=target(envrun,name);assert os.stat(Path('/proc',str(pid),'root/var/lib/meshstrata-node/logs')).st_dev==os.stat(mounted_logs(envrun,name)).st_dev
   subprocess.run(['nsenter','--target',str(pid),'--mount','--root=/proc/'+str(pid)+'/root','--wd=/','/bin/mount','-o','remount,rw','/var/lib/meshstrata-node/logs'],capture_output=True,check=True,timeout=10)
  after=log_mounts(pid);assert after and all('rw'in r['options'].split(',')for r in after)
  evidence.append(dict(pid=pid,before_parent_restore_only=rows,after_complete_test_restore=after))
 return evidence
