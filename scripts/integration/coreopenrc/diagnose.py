#!/usr/bin/env python3
"""Same-window native OpenRC, private /run and owned supervisor signal facts."""
import collections,contextlib,hashlib,json,os,pathlib,signal,socket,stat,subprocess,sys,threading,time,traceback
sys.dont_write_bytecode=True
ROOT=pathlib.Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'scripts/integration/coredeploy'))
from environment import owned,target,command
from support import Instance,sha
from prefix import mapped,bind,lib
def main():
 run,ram=owned(pathlib.Path(sys.argv[1]));case=sys.argv[2]if len(sys.argv)>2 else'alpine-openrc';pid,root,meta=target(run,case);out=(ram/(sys.argv[3]if len(sys.argv)>3 else'openrc-diagnose2')).resolve();assert out.parent==ram and not out.exists();os.umask(0o077);out.mkdir(mode=0o700);inst=Instance(run,case,out);h=json.loads((run/'reviewed-handoff.json').read_text());bind(inst,h);live=pathlib.Path('/proc')/str(pid)/'root';ns={n:os.readlink(pathlib.Path('/proc')/str(pid)/'ns'/n)for n in('pid','mnt','net','cgroup')};cfg=json.loads((root/'etc/meshstrata-controller/controller.json').read_text());origin=cfg['secure']['public_origin'];http=lib.HTTP(origin,root/'secure/web-ca.pem');tracers=[];events=[];result='incomplete';failure=None;hashes={};started=time.monotonic();last=None
 def append(name,value):
  with(out/name).open('a')as f:f.write(json.dumps(value)+'\n');f.flush();os.fsync(f.fileno())
 def stamp():return lib.stamp()
 def proc(p):
  s={x.split(':',1)[0]:x.split(':',1)[1].strip()for x in(p/'status').read_text().splitlines()if ':'in x};exe=os.readlink(p/'exe');st=(p/'exe').stat();key=(st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns)
  if key not in hashes:hashes[key]=sha(p/'exe')
  argv=(p/'cmdline').read_bytes();fields=(p/'stat').read_text().rsplit(')',1)[1].split();return dict(pid=int(p.name),start=fields[19],ppid=int(s['PPid']),uid=s['Uid'],nspid=s.get('NSpid'),nspgid=s.get('NSpgid'),nssid=s.get('NSsid'),signal_masks={k:s.get(k)for k in('SigPnd','SigBlk','SigIgn','SigCgt')},exe=exe,sha256=hashes[key],argv0=argv.split(b'\0')[0].decode(errors='replace'),argv_sha256=hashlib.sha256(argv).hexdigest(),root=os.readlink(p/'root'),namespaces={k:os.readlink(p/'ns'/k)for k in ns},cgroup=(p/'cgroup').read_text(),rss=s.get('VmRSS'),fds={str(fd):os.readlink(p/'fd'/str(fd))if(p/'fd'/str(fd)).exists()else'[closed]'for fd in(0,1,2)})
 def file(path):
  try:
   s=path.lstat();r=dict(inode=s.st_ino,device=s.st_dev,uid=s.st_uid,gid=s.st_gid,mode=stat.S_IMODE(s.st_mode),type=stat.S_IFMT(s.st_mode),size=s.st_size)
   if stat.S_ISLNK(s.st_mode):r['link']=os.readlink(path)
   elif stat.S_ISREG(s.st_mode)and s.st_size<=4096 and path.name in('meshstrata-controller.pid','meshstrata-node.pid','pid','child_pid','start_time','pidfile','softlevel'):r['safe_content']=path.read_text(errors='replace')
   return r
  except FileNotFoundError:return dict(absent=True)
 def snapshot(label):
  procs=[]
  for p in pathlib.Path('/proc').iterdir():
   if not p.name.isdigit():continue
   try:
    if os.readlink(p/'ns/pid')!=ns['pid']:continue
    argv=(p/'cmdline').read_bytes();exe=pathlib.Path(os.readlink(p/'exe')).name
    if int(p.name)==pid or exe in('meshstrata-controller','meshstrata-agent','mihomo')or b'supervise-daemon'in argv.split(b'\0')[0]:procs.append(proc(p))
   except(OSError,ProcessLookupError):pass
  fs={};names=['run/meshstrata-controller.pid','run/meshstrata-node.pid','run/openrc/softlevel']
  for state in('started','starting','stopping','inactive','failed'):
   for role in('controller','node'):names.append('run/openrc/'+state+'/meshstrata-'+role)
  for base in('run/openrc/daemons/meshstrata-controller','run/openrc/daemons/meshstrata-node','run/supervise-daemon/meshstrata-controller','run/supervise-daemon/meshstrata-node'):
   names.append(base);p=live/base
   if p.is_dir():names += [str(q.relative_to(live))for q in p.rglob('*')if len(q.relative_to(p).parts)<=2]
  for name in names:fs[name]=file(live/name)
  sockets=[];port=int(cfg['listen_address'].rsplit(':',1)[1]);inodes=set()
  for name in('tcp','tcp6'):
   for line in(pathlib.Path('/proc')/str(pid)/'net'/name).read_text().splitlines()[1:]:
    v=line.split()
    if v[3]=='0A'and int(v[1].split(':')[1],16)==port:inodes.add(v[9])
  for v in procs:
   if pathlib.Path(v['exe']).name!='meshstrata-controller':continue
   for f in(pathlib.Path('/proc')/str(v['pid'])/'fd').iterdir():
    with contextlib.suppress(OSError):
     link=os.readlink(f)
     if link.startswith('socket:[')and link[8:-1]in inodes:sockets.append(dict(pid=v['pid'],start=v['start'],fd=f.name,socket_inode=link[8:-1],port=port))
  try:https=http.raw('GET','/readyz',status=(200,503),authenticated=False)[2]
  except BaseException as e:https=type(e).__name__
  row=dict(label=label,at=stamp(),seconds=round(time.monotonic()-started,6),init_pid=pid,init_namespaces=ns,run=file(live/'run'),host_run=file(root/'run'),processes=procs,OpenRC_runtime=fs,HTTPS=https,listen_socket_owners=sockets,resources=dict(tmp_free=os.statvfs(ram).f_bavail*os.statvfs(ram).f_frsize,root_free=os.statvfs(ROOT).f_bavail*os.statvfs(ROOT).f_frsize,meminfo={x.split(':')[0]:x.split(':')[1].strip()for x in pathlib.Path('/proc/meminfo').read_text().splitlines()if x.startswith(('MemAvailable:','SwapFree:'))}));append('snapshots.jsonl',row);return row
 def cmd(label,argv,timeout=60):
  before=snapshot(label+'-before');began=stamp();v=subprocess.run(command(run,case,*argv),capture_output=True,timeout=timeout);(out/(label+'.stdout')).write_bytes(v.stdout);(out/(label+'.stderr')).write_bytes(v.stderr);row=dict(label=label,started=began,ended=stamp(),argv=argv,exit=v.returncode,stdout=v.stdout.decode(errors='replace'),stderr=v.stderr.decode(errors='replace'));append('commands.jsonl',row);after=snapshot(label+'-after');print(label+' exit '+str(v.returncode),flush=True);return v,after
 def supervisors(row):return[p for p in row['processes']if'supervise-daemon'in p['argv0']]
 def attach(row):
  for p in supervisors(row):
   label='supervisor-'+str(p['pid']);log=(out/(label+'-tracer.log')).open('wb');t=subprocess.Popen(['strace','-ff','-ttt','-s','96','-e','trace=process,signal,prctl,setsid,unlink,unlinkat,rename,renameat','-e','signal=!SIGURG','-p',str(p['pid']),'-o',str(out/label)],stdout=log,stderr=log);tracers.append((t,log));time.sleep(.15)
 try:
  v,first=cmd('initial-native-status',['rc-service','meshstrata-controller','status']);assert v.returncode==0 and first['HTTPS']==200 and supervisors(first),'native initial baseline unavailable';attach(first)
  # Same exact root/proc/run, only clear the command environment as production does.
  cmd('initial-clean-status',['env','-i','PATH=/usr/sbin:/usr/bin:/sbin:/bin','LANG=C','rc-service','meshstrata-controller','status'])
  context=['sh','-c','printf "pid=%s ppid=%s\\n" "$$" "$PPID"; for n in pid mnt net cgroup; do readlink /proc/self/ns/$n; readlink /proc/1/ns/$n; done; cat /proc/self/cgroup; stat -c "%d %i %u %g %a" /run /run/openrc; for k in RC_SVCDIR RC_SYS RC_SVCNAME RC_SERVICE; do printenv "$k" || :; done']
  cmd('native-command-context',context)
  v,stopped=cmd('normal-manager-stop-controller',['rc-service','meshstrata-controller','stop']);assert v.returncode==0;assert not[p for p in stopped['processes']if pathlib.Path(p['exe']).name=='meshstrata-controller'],'normal stop left Controller alive';events.append('normal_stop_actual_Controller_exit')
  v,started_row=cmd('normal-manager-start-controller',['rc-service','meshstrata-controller','start']);assert v.returncode==0;attach(started_row)
  for i in range(8):
   v,row=cmd('post-start-status-'+str(i),['rc-service','meshstrata-controller','status']);assert v.returncode==0 and row['HTTPS']==200 and supervisors(row),'first supervision/status mismatch after normal native start';time.sleep(.5)
  events.append('normal_start_same_native_manager_real_supervisor_and_HTTPS')
  # A single supported same-addon reentry, no install/input/identity rotation.
  args=mapped(h,'install_both_continue');
  for flag in('--node-input','--node-ca-file','--node-ca-fingerprint','--api-endpoint','--protect-endpoint'):
   if flag in args:i=args.index(flag);del args[i:i+2]
  v,row=cmd('same-addon-owned-both-reentry',args,180);assert v.returncode==0;assert json.loads(v.stdout)['state']=='both_installed'
  v,row=cmd('after-reentry-native-status',['rc-service','meshstrata-controller','status']);assert v.returncode==0 and row['HTTPS']==200 and supervisors(row),'first supervision mismatch after reentry';events.append('supported_reentry_no_duplicate_identity');result='pass_serial_native_lifecycle_and_reentry'
 except BaseException as e:failure=dict(type=type(e).__name__,message=str(e)[:180]);(out/'private-traceback.txt').write_text(traceback.format_exc());result='first_discriminating_breakpoint'
 finally:
  last=snapshot('before-any-cleanup');
  for p,log in tracers:
   if p.poll()is None:
    p.send_signal(signal.SIGINT)
    with contextlib.suppress(subprocess.TimeoutExpired):p.wait(5)
   log.close()
  data=dict(result=result,failure=failure,events=events,last=last,private_output=str(out),no_cleanup_or_status_reset_before_last_snapshot=True);(out/'result.json').write_text(json.dumps(data,indent=2));(run/'openrc-diagnose1-result.json').write_text(json.dumps(data,indent=2));public=dict(status=result,failure=failure,events=events,private_result=str(out/'result.json'),candidate_unchanged=True,product_patch=False,old_pidfile_null_not_valid_absence_proof=True,live_run_view='/proc/INIT/root/run');(ROOT/'.local/core-egress-openrc-observation.json').write_text(json.dumps(public,indent=2));print(json.dumps(public))
 return 0 if result.startswith('pass_')else 1
if __name__=='__main__':raise SystemExit(main())
