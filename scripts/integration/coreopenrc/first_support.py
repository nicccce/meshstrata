"""Owned cgroup/session entry which preserves the actual protected stdin pipe."""
import pathlib,subprocess,os
import complete as c
from environment import command
class Instance(c.Instance):
 def join_owned_cgroup(self):
  cg=pathlib.Path((self.root/'.cd-cgroup').read_text().strip());assert cg.parent==pathlib.Path('/sys/fs/cgroup')and cg.name.startswith('meshstrata-cd-'+self.run.name+'-'+self.name+'-')
  with(cg/'cgroup.procs').open('w')as f:f.write(str(os.getpid()))
 def popen(self,argv,**kwargs):
  assert 'preexec_fn'not in kwargs and 'start_new_session'not in kwargs
  return subprocess.Popen(command(self.run,self.name,*map(str,argv)),start_new_session=True,preexec_fn=self.join_owned_cgroup,**kwargs)
 def cli(self,*argv,check=True,stdin=None,timeout=60,label='command'):
  p=self.popen(argv,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
  try:stdout,stderr=p.communicate(stdin,timeout=timeout)
  except subprocess.TimeoutExpired:
   p.terminate();stdout,stderr=p.communicate(timeout=10);raise
  v=subprocess.CompletedProcess(argv,p.returncode,stdout,stderr)
  if check and v.returncode:raise AssertionError('own '+label+' refused; private diagnostics retained')
  return v
