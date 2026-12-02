#!/usr/bin/env python3
"""Read-only version-spawn comparison, no installer replay or API mutation."""
import contextlib,json,os,shutil,subprocess,sys,time
from pathlib import Path
sys.dont_write_bytecode=True
from environment import ROOT,owned,target,command
from manage import stop
run=owned(Path(sys.argv[1]));out=run/(sys.argv[2] if len(sys.argv)>2 else 'diagnosis1');assert out.parent==run;out.mkdir(mode=0o700)
if (run/'teardown.json').exists():shutil.copyfile(run/'teardown.json',out/'prior-teardown.json')
env=dict(os.environ,CGO_ENABLED='0',GOMAXPROCS='1',GOPROXY='off',GOSUMDB='off',GOCACHE=str(ROOT/'.local/cache/go'))
shutil.copyfile(Path(__file__).with_name('child_probe.go.in'),out/'child_probe.go')
subprocess.run(['go','build','-p','1','-o',str(out/'child-probe'),str(out/'child_probe.go')],env=env,check=True)
root=run/'ubuntu-root';shutil.copyfile(out/'child-probe',root/'prerequisite/child-probe');(root/'prerequisite/child-probe').chmod(0o755)
with open(out/'boot.log','wb') as log:
 boot=subprocess.Popen([str(Path(__file__).with_name('boot.sh')),str(root),'ubuntu'],stdout=log,stderr=log,start_new_session=True)
try:
 for _ in range(150):
  try:pid,_=target(run,'ubuntu');break
  except (RuntimeError,FileNotFoundError):time.sleep(.2)
 else:raise RuntimeError('own diagnostic init did not start')
 state=(root/'var/lib/meshstrata-node').stat();results={}
 for name,prefix in [('direct',[]),('sudo',['sudo'])]:
  argv=command(run,'ubuntu',*prefix,'/prerequisite/child-probe',str(state.st_uid),str(state.st_gid))
  argv=[('--wd=/proc/'+str(pid)+'/root/offline') if a.startswith('--wd=') else a for a in argv]
  p=subprocess.run(argv,capture_output=True,timeout=20)
  results[name]=dict(exit_code=p.returncode,stdout=json.loads(p.stdout) if p.stdout else None,stderr=p.stderr.decode())
 (out/'result.json').write_text(json.dumps(dict(scope='same frozen Agent version only; no setup, stdin token, business API writes, or product edits',comparisons=results),indent=2)+'\n')
 print(json.dumps(results))
finally:
 stop(run)
