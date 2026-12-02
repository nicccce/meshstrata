#!/usr/bin/env python3
"""Detached read-only witness spanning the operator tool/session return."""
import contextlib,json,os,pathlib,signal,subprocess,sys,time
sys.dont_write_bytecode=True
ROOT=pathlib.Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'scripts/integration/coredeploy'));sys.path.insert(0,str(ROOT/'scripts/integration/coreopenrc'))
from environment import owned,target,command
from prefix import lib
from lifetime import identity,matching
run,ram=owned(pathlib.Path(sys.argv[1]));case=sys.argv[2];out=pathlib.Path(sys.argv[3]);assert out.parent==ram;pid,root,_=target(run,case);cfg=json.loads((root/'etc/meshstrata-controller/controller.json').read_text());http=lib.HTTP(cfg['secure']['public_origin'],root/'secure/web-ca.pem');end=time.monotonic()+100
while time.monotonic()<end and not(out/'subject.json').exists():time.sleep(.05)
if not(out/'subject.json').exists():raise SystemExit('subject unavailable')
subject=json.loads((out/'subject.json').read_text());supervisor=subject['supervisor'];assert identity(supervisor['pid'])['start']==supervisor['start'];log=(out/'witness-tracer.log').open('wb');trace=subprocess.Popen(['strace','-ff','-ttt','-e','trace=process,signal,prctl,unlink,unlinkat','-e','signal=!SIGURG','-p',str(supervisor['pid']),'-o',str(out/'signal')],stdout=log,stderr=log,start_new_session=True);time.sleep(.3);(out/'witness-attached.json').write_text(json.dumps(dict(pid=os.getpid(),pgid=os.getpgrp(),sid=os.getsid(0),trace_pid=trace.pid,at=lib.stamp())));rows=[];started=time.monotonic()
while time.monotonic()-started<150:
 row=dict(at=lib.stamp(),operator_returning=(out/'operator-returning.json').exists(),supervisor=identity(supervisor['pid']),controllers=matching(pid,root))
 try:row['HTTPS']=http.raw('GET','/readyz',status=(200,503),authenticated=False)[2]
 except Exception as e:row['HTTPS_error']=type(e).__name__
 try:
  v=subprocess.run(command(run,case,'rc-service','meshstrata-controller','status'),capture_output=True,timeout=8,start_new_session=True);row.update(status_exit=v.returncode,stdout=v.stdout.decode(),stderr=v.stderr.decode())
 except Exception as e:row['status_error']=type(e).__name__
 rows.append(row)
 with(out/'witness.jsonl').open('a')as f:f.write(json.dumps(row)+'\n');f.flush();os.fsync(f.fileno())
 if(out/'exec-session-collected.json').exists()and time.time()-(out/'exec-session-collected.json').stat().st_mtime>6:break
 time.sleep(.4)
if trace.poll()is None:
 trace.send_signal(signal.SIGINT)
 with contextlib.suppress(subprocess.TimeoutExpired):trace.wait(5)
log.close();alive=all(x['supervisor']and x['supervisor']['start']==supervisor['start']for x in rows);healthy=all(x.get('status_exit')==0 and x.get('HTTPS')==200 for x in rows);data=dict(supervisor_preserved=alive,status_and_HTTPS_consistent=healthy,samples=len(rows),status_counts={str(v):sum(x.get('status_exit')==v for x in rows)for v in{r.get('status_exit')for r in rows}},subject=subject,actual_normal_stop_start=subject['actual_normal_stop_and_start'],detached_witness=True,at=lib.stamp());(out/'result.json').write_text(json.dumps(data,indent=2));print(json.dumps({k:data[k]for k in('supervisor_preserved','status_and_HTTPS_consistent','samples','status_counts')}))
