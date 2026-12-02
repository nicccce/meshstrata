#!/usr/bin/env python3
import json,subprocess,sys
from pathlib import Path
sys.dont_write_bytecode=True
from environment import owned,target
run=owned(Path(sys.argv[1]));name=sys.argv[2];source=Path(sys.argv[3]).resolve();pid,_=target(run,name);i=1
while(run/(name+'-both'+str(i))).exists():i+=1
out=run/(name+'-both'+str(i));rc=1
try:rc=subprocess.run(['nsenter','--target',str(pid),'--net','python3',str(Path(__file__).with_name('both.py')),'--run',str(run),'--platform',name,'--source',str(source),'--out',str(out)]).returncode
finally:
 teardown=subprocess.run(['python3',str(Path(__file__).with_name('manage.py')),'stop',str(run),name]).returncode
 (run/('last-both-'+name+'.json')).write_text(json.dumps(dict(output=str(out),exit_code=rc,teardown_exit_code=teardown),indent=2))
raise SystemExit(rc or teardown)
