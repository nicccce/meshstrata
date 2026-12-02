#!/usr/bin/env python3
"""B16 isolated actual services + production logger replay; never host services."""
import argparse,hashlib,http.client,json,os,signal,socket,subprocess,time,urllib.request
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
os.umask(0o077)
class UnixHTTP(http.client.HTTPConnection):
 def __init__(self,path):super().__init__('localhost',timeout=180);self.path=str(path)
 def connect(self):self.sock=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM);self.sock.connect(self.path)
def request(path,route,method='GET'):
 c=UnixHTTP(path)
 try:
  c.request(method,route);r=c.getresponse();body=r.read();assert r.status in (200,204),(route,r.status)
  return json.loads(body) if body else None
 finally:c.close()
def wait(fn,timeout=20):
 end=time.monotonic()+timeout
 while time.monotonic()<end:
  try:return fn()
  except (OSError,AssertionError,http.client.HTTPException):time.sleep(.05)
 raise RuntimeError('isolated operation timed out')
def write(path,value):path.write_text(json.dumps(value));path.chmod(0o600)
def inventory(state,component):
 files=sorted((state/'logs').glob(component+'.*.log'));sizes=[p.stat().st_size for p in files]
 assert len(files)<=4 and all(n<=5<<20 for n in sizes) and sum(sizes)<=20<<20
 for p in files:
  assert p.stat().st_mode&0o777==0o600
  for line in p.read_bytes().splitlines():json.loads(line)
 return {'names':[p.name for p in files],'sizes':sizes,'total':sum(sizes)}
def main():
 parser=argparse.ArgumentParser();parser.add_argument('private_root',type=Path);args=parser.parse_args()
 base=args.private_root.resolve();assert base.is_relative_to(ROOT/'.local/b16');base.mkdir(mode=0o700)
 owned=[];events=[];results={};streams=[]
 def launch(name,cfg):
  path=base/(name+'.json');write(path,cfg)
  out=(base/(name+'.stdout')).open('ab');err=(base/(name+'.stderr')).open('ab');streams.extend([out,err])
  p=subprocess.Popen([str(ROOT/'.local/b16'/name),'run','-config',str(path)],stdout=out,stderr=err);owned.append(p);return p
 def stop(p,kill=False):
  if p.poll() is None:p.kill() if kill else p.terminate()
  try:p.wait(timeout=10)
  except subprocess.TimeoutExpired:p.kill();p.wait(timeout=5)
 try:
  state=base/'replay-state';cfg={'state_dir':str(state)};p=launch('replay',cfg);sock=state/'health.sock'
  assert wait(lambda:request(sock,'/healthz'))['Logging']['state']=='ready'
  # ~50 MiB of real safe structured JSON through normal command.Execute.
  for _ in range(20):
   first=request(sock,'/replay?count=5000','POST');assert first['Logging']['state']=='ready'
   assert request(sock,'/healthz')['Status']=='ready'
  before=inventory(state,'agent');assert len(before['sizes'])==4 and before['total']>15<<20
  events.append('100000_production_json_records_actual_sizes_within_default_budget')
  stop(p,True);p=launch('replay',cfg);wait(lambda:request(sock,'/healthz'))
  request(sock,'/replay?count=1','POST');after=inventory(state,'agent');assert before['names']==after['names']
  events.append('sigkill_and_normal_restart_keep_existing_rotation_age_and_append_stream')
  stop(p)
  # A separate child volume limit affects fixture regular files only, not the
  # Controller SQLite. It produces actual EFBIG, not an injected return code.
  limited=base/'limited-state';cfg={'state_dir':str(limited)};p=launch('replay',cfg);sock=limited/'health.sock';wait(lambda:request(sock,'/healthz'))
  request(sock,'/file-limit','POST');failed=request(sock,'/replay?count=5000','POST')
  assert failed['Logging']['state']=='degraded' and failed['Logging']['code']=='LOG_FILE_LIMIT'
  assert request(sock,'/healthz')['Status']=='ready'
  assert max(inventory(limited,'agent')['sizes'])<=1<<20
  request(sock,'/recover','POST');recovered=request(sock,'/replay?count=100','POST');assert recovered['Logging']['state']=='ready'
  results['actual_file_limit']={'degraded':failed['Logging'],'recovered':recovered['Logging'],'files':inventory(limited,'agent')}
  events.append('actual_rlimit_file_full_http_health_available_and_recovery')
  stop(p)
  expiring=base/'expiry-state';p=launch('replay',{'state_dir':str(expiring),'log_retention_seconds':1});sock=expiring/'health.sock';wait(lambda:request(sock,'/healthz'));request(sock,'/replay?count=10','POST');assert inventory(expiring,'agent')['sizes']
  deadline=time.monotonic()+3
  while inventory(expiring,'agent')['sizes'] and time.monotonic()<deadline:time.sleep(.025)
  assert not inventory(expiring,'agent')['sizes'];assert request(sock,'/healthz')['Status']=='ready';stop(p)
  events.append('real_clock_idle_expiry_removed_without_requests_or_host_clock_change')
  agent=base/'agent-state';p=launch('agent',{'state_dir':str(agent),'log_level':'info'});health=wait(lambda:request(agent/'health.sock','/healthz'));assert health['status']=='ok' and health['logging']['state']=='ready'
  stop(p);assert inventory(agent,'agent')['sizes'];p=launch('agent',{'state_dir':str(agent),'log_level':'info'});wait(lambda:request(agent/'health.sock','/healthz'));stop(p)
  events.append('actual_agent_normal_cli_health_and_restart_with_supported_info_level')
  with socket.socket() as s:s.bind(('127.0.0.1',0));port=s.getsockname()[1]
  controller=base/'controller-state';cfg={'state_dir':str(controller),'listen_address':f'127.0.0.1:{port}','log_level':'info'}
  p=launch('controller',cfg)
  def ready():
   with urllib.request.urlopen(f'http://127.0.0.1:{port}/readyz',timeout=2) as r:return json.load(r)
  assert wait(ready)['logging']['state']=='ready';stop(p)
  p=launch('controller',cfg);assert wait(ready)['status']=='ready';stop(p);assert inventory(controller,'controller')['sizes']
  events.append('actual_controller_normal_cli_readiness_and_restart')
  results.update(default_before=before,default_after=after,checks=events,real_clock='1 second policy using real wall time; full 7 day boundary uses injected writer clock in Go tests',os=Path('/etc/os-release').read_text().splitlines()[0],agents_with_control_or_business=False)
  for stream in streams:stream.flush()
  duplicates={p.name:p.stat().st_size for p in base.glob('*.std*')};assert not any(duplicates.values()),duplicates
  results['duplicate_stdout_stderr_bytes']=duplicates
  write(base/'result.json',results)
  print(json.dumps({'checks':events,'default_file_sizes':before['sizes'],'default_total':before['total'],'private_result':str(base/'result.json')},indent=2))
 finally:
  for p in owned:stop(p)
  for stream in streams:stream.close()
if __name__=='__main__':main()
