#!/usr/bin/env python3
"""One normal manager stop/start; identify supervisor execution-session ownership."""
import argparse,hashlib,json,os,pathlib,subprocess,sys,time
sys.dont_write_bytecode=True
ROOT=pathlib.Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'scripts/integration/coredeploy'))
from environment import owned,target,command
from prefix import lib
def identity(p):
 try:
  base=pathlib.Path('/proc')/str(p);s={x.split(':',1)[0]:x.split(':',1)[1].strip()for x in(base/'status').read_text().splitlines()if ':'in x};return dict(pid=p,start=(base/'stat').read_text().rsplit(')',1)[1].split()[19],ppid=int(s['PPid']),nspid=s.get('NSpid'),nspgid=s.get('NSpgid'),nssid=s.get('NSsid'),host_pgid=os.getpgid(p),host_sid=os.getsid(p),uid=s['Uid'],exe=os.readlink(base/'exe'),cgroup=(base/'cgroup').read_text())
 except OSError:return None
def matching(pid,root,supervisor=False):
 ns=os.readlink(pathlib.Path('/proc')/str(pid)/'ns/pid');rows=[]
 for p in pathlib.Path('/proc').iterdir():
  if not p.name.isdigit():continue
  try:
   if os.readlink(p/'ns/pid')!=ns:continue
   argv=(p/'cmdline').read_bytes().split(b'\0')
   if supervisor:
    if b'supervise-daemon'not in argv[0]or b'meshstrata-controller'not in b' '.join(argv):continue
   elif pathlib.Path(os.readlink(p/'exe')).name!='meshstrata-controller':continue
   row=identity(int(p.name))
   if row:rows.append(row)
  except OSError:pass
 return rows
def main():
 p=argparse.ArgumentParser();p.add_argument('run',type=pathlib.Path);p.add_argument('case');p.add_argument('out',type=pathlib.Path);p.add_argument('--isolate',action='store_true');a=p.parse_args();run,ram=owned(a.run);pid,root,_=target(run,a.case);out=a.out.resolve();assert out.parent==ram and out.exists();live=pathlib.Path('/proc')/str(pid)/'root';cfg=json.loads((root/'etc/meshstrata-controller/controller.json').read_text());http=lib.HTTP(cfg['secure']['public_origin'],root/'secure/web-ca.pem');events=[]
 def cmd(label,args):
  start=lib.stamp();v=subprocess.run(command(run,a.case,*args),capture_output=True,timeout=45,start_new_session=a.isolate);(out/(label+'.stdout')).write_bytes(v.stdout);(out/(label+'.stderr')).write_bytes(v.stderr);events.append(dict(label=label,started=start,ended=lib.stamp(),exit=v.returncode));(out/'operator-events.json').write_text(json.dumps(events,indent=2));assert v.returncode==0,label+' rejected';return v
 cmd('native-initial-status',['rc-service','meshstrata-controller','status']);assert len(matching(pid,root,True))==1
 cmd('native-stop',['rc-service','meshstrata-controller','stop']);end=time.monotonic()+15
 while matching(pid,root)and time.monotonic()<end:time.sleep(.1)
 assert not matching(pid,root),'actual Controller remains after normal stop'
 cmd('native-start',['rc-service','meshstrata-controller','start']);end=time.monotonic()+25
 while time.monotonic()<end:
  try:
   if http.raw('GET','/readyz',status=(200,503),authenticated=False)[2]==200:break
  except Exception:pass
  time.sleep(.2)
 else:raise RuntimeError('bounded async readiness not reached')
 cmd('native-started-status',['rc-service','meshstrata-controller','status']);sup=matching(pid,root,True);child=matching(pid,root);assert len(sup)==len(child)==1;assert child[0]['ppid']==sup[0]['pid'];subject=dict(case=a.case,init=identity(pid),operator=identity(os.getpid()),operator_pgid=os.getpgrp(),operator_sid=os.getsid(0),isolate=a.isolate,supervisor=sup[0],controller=child[0],private_pidfile=(live/'run/meshstrata-controller.pid').read_text(),actual_normal_stop_and_start=True,at=lib.stamp());(out/'subject.json').write_text(json.dumps(subject,indent=2));end=time.monotonic()+8
 while time.monotonic()<end and not(out/'witness-attached.json').exists():time.sleep(.05)
 assert(out/'witness-attached.json').exists(),'independent witness not ready';(out/'operator-returning.json').write_text(json.dumps(dict(at=lib.stamp(),pgrp=os.getpgrp(),sid=os.getsid(0))));print(json.dumps(dict(operator='normal_stop_start_complete',isolate=a.isolate,supervisor_same_pgrp_as_operator=sup[0]['host_pgid']==os.getpgrp(),supervisor_same_session_as_operator=sup[0]['host_sid']==os.getsid(0))))
if __name__=='__main__':main()
