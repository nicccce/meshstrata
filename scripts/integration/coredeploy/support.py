"""Read-only service observations and normal commands inside one OWN root."""
import contextlib,hashlib,json,os,stat,subprocess,time
from pathlib import Path
from environment import ROOT,owned,target,command,resources

def sha(path):
 with Path(path).open('rb')as f:return hashlib.file_digest(f,'sha256').hexdigest()
def wait(fn,seconds=35):
 end=time.monotonic()+seconds;last=None
 while time.monotonic()<end:
  try:
   value=fn()
   if value:return value
  except(OSError,AssertionError,ValueError)as error:last=type(error).__name__
  time.sleep(.15)
 raise RuntimeError('own instance bounded wait: '+str(last))
class Instance:
 def __init__(self,run,name,output):
  self.run,self.ram=owned(run);self.name=name;self.output=Path(output);self.pid,self.root,self.meta=target(run,name);self.secrets=[];self.started={}
  assert self.output.is_relative_to(self.ram)
 def cli(self,*argv,check=True,stdin=None,timeout=60,label='command'):
  p=subprocess.run(command(self.run,self.name,*map(str,argv)),input=stdin,capture_output=True,timeout=timeout)
  if p.returncode and check:
   log=self.output/('failure-'+str(time.time_ns()));log.mkdir(mode=0o700)
   for stream,raw in [('stdout',p.stdout),('stderr',p.stderr)]:
    for value in self.secrets:
     if value:raw=raw.replace(value.encode(),b'[redacted]')
    (log/(stream+'.txt')).write_bytes(raw)
   raise AssertionError('own '+label+' refused; private diagnostics preserved')
  return p
 def service(self,role,action):
  unit='meshstrata-'+('node'if role=='agent'else'controller')
  if self.name=='ubuntu'and action in ('start','restart'):
   last=self.started.get(role,time.monotonic()-16);delay=15.2-(time.monotonic()-last)
   if delay>0:time.sleep(delay)
   self.started[role]=time.monotonic()
  return self.cli(*(['systemctl',action,unit]if self.name=='ubuntu'else['rc-service',unit,action]),label=role+' service '+action,timeout=45)
 def processes(self,role,expected):
  found=[];name='meshstrata-'+('agent'if role=='agent'else'controller')
  for path in Path('/proc').iterdir():
   if not path.name.isdigit():continue
   try:
    if Path(os.readlink(path/'root'))!=self.root:continue
    exe=os.readlink(path/'exe')
    if name not in Path(exe).name:continue
    digest=sha(path/'exe')
    if digest!=expected:continue
    fields={line.split(':',1)[0]:line.split(':',1)[1].strip()for line in(path/'status').read_text().splitlines()if ':'in line}
    uid=int(fields['Uid'].split()[0]);gid=int(fields['Gid'].split()[0]);fds={str(fd):os.readlink(path/'fd'/str(fd))for fd in (1,2)}
    null=all(stat.S_ISCHR(os.stat(path/'fd'/str(fd)).st_mode)and os.stat(path/'fd'/str(fd)).st_rdev==os.makedev(1,3)for fd in (1,2))
    found.append(dict(pid=int(path.name),exe=exe,sha256=digest,uid=uid,gid=gid,fd=fds,stdout_stderr_null=null))
   except(FileNotFoundError,ProcessLookupError,PermissionError):pass
  return found
 def service_snapshot(self,role,expected):
  unit='meshstrata-'+('node'if role=='agent'else'controller')
  procs=wait(lambda:self.processes(role,expected));assert len(procs)==1,'one exact role process required'
  if self.name=='ubuntu':
   p=self.cli('systemctl','show',unit,'--property=ActiveState,SubState,User,Group,MainPID,FragmentPath,DropInPaths,StandardOutput,StandardError,StartLimitBurst,StartLimitIntervalUSec');values=dict(line.split('=',1)for line in p.stdout.decode().splitlines()if '='in line)
   assert values['ActiveState']=='active'and values['SubState']=='running';template='etc/systemd/system/'+unit+'.service';user=values['User']
  else:
   p=self.cli('rc-service',unit,'status');values=dict(status=p.stdout.decode());template='etc/init.d/'+unit;user=None
  account=next((line.split(':')for line in(self.root/'etc/passwd').read_text().splitlines()if int(line.split(':')[2])==procs[0]['uid']),None);assert account
  if user:assert account[0]==user
  return dict(role=role,process=procs[0],account=account[0],service=values,template_sha256=sha(self.root/template),template=template)
 def ns_mount(self,*args):
  return subprocess.run(['nsenter','--target',str(self.pid),'--mount',*map(str,args)],capture_output=True,check=True,timeout=15)
 def bind_candidate(self,directory):
  assert Path(directory).is_dir();self.ns_mount('mount','--bind',directory,self.root/'candidate');self.ns_mount('mount','-o','remount,bind,ro',self.root/'candidate')
 def agent_health(self,config='/etc/meshstrata-node/agent.json'):
  p=self.cli('/opt/meshstrata-node/meshstrata-agent','healthcheck','-config',config,check=False,timeout=10)
  return json.loads(p.stdout)if p.returncode==0 else None
 def identity_hashes(self,config='/etc/meshstrata-node/agent.json'):
  cfg=json.loads((self.root/config.lstrip('/')).read_text());base=self.root/cfg['state_dir'].lstrip('/')
  return {n:sha(base/n)for n in ['identity/management-identity.json','setup/material.json','runtime/checkpoint.key']if(base/n).exists()}
 def disk(self,reserve=64<<20,anticipated=0):
  _,ram=owned(self.run);available=os.statvfs(ram).f_bavail*os.statvfs(ram).f_frsize;assert available-anticipated>=reserve,'own RAM workspace deficit '+str(max(0,reserve+anticipated-available))+' bytes';report=dict(tmp_free=available,anticipated=anticipated,reserve=reserve)
  report['root_free_bytes']=os.statvfs(ROOT).f_bavail*os.statvfs(ROOT).f_frsize
  assert report['root_free_bytes']>=4<<20,'retain4MiB root metadata margin; product writes must stay in own RAM root'
  return report
