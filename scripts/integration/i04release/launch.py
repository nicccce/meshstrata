#!/usr/bin/env python3
import json,subprocess,sys,time
from pathlib import Path
sys.dont_write_bytecode=True
from environment import owned,target
run=owned(Path(sys.argv[1]));pid,_=target(run,'ubuntu')
number=1
while (run/f'journey{number}').exists():number+=1
out=run/f'journey{number}';rc=1
try:
    argv=['nsenter','--target',str(pid),'--net','python3',str(Path(__file__).with_name('local.py')),'--run',str(run),'--output',str(out)]
    if len(sys.argv)>2:argv+=['--resume-journey',str(Path(sys.argv[2]).resolve())]
    rc=subprocess.run(argv).returncode
finally:
    teardown=subprocess.run(['python3',str(Path(__file__).with_name('manage.py')),'stop',str(run)]).returncode
    (run/'last-run.json').write_text(json.dumps(dict(output=str(out),exit_code=rc,teardown_exit_code=teardown),indent=2)+'\n')
raise SystemExit(rc or teardown)
