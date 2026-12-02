#!/usr/bin/env python3
import json,subprocess,sys
from pathlib import Path
sys.dont_write_bytecode=True
from environment import owned,target
run=owned(Path(sys.argv[1]));name=sys.argv[2];pid,_=target(run,name);i=1
while(run/(name+'-probe'+str(i))).exists():i+=1
out=run/(name+'-probe'+str(i));rc=1
try:
 argv=['nsenter','--target',str(pid),'--net','python3',str(Path(__file__).with_name('probe.py')),'--run',str(run),'--platform',name,'--out',str(out)]
 if len(sys.argv)>3:argv+=['--resume-source',str(Path(sys.argv[3]).resolve())]
 rc=subprocess.run(argv).returncode
finally:
 teardown=subprocess.run(['python3',str(Path(__file__).with_name('manage.py')),'stop',str(run),name]).returncode
 (run/('last-probe-'+name+'.json')).write_text(json.dumps(dict(output=str(out),exit_code=rc,teardown_exit_code=teardown),indent=2))
raise SystemExit(rc or teardown)
