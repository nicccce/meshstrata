#!/usr/bin/env python3
import json,os,signal,sys,time
from pathlib import Path
run=Path(sys.argv[1]);side=sys.argv[2];assert os.getpid()==1 and side in('server','client');assert (run/'owner.json').is_file()
stop=False
def terminate(*_):
 global stop;stop=True
signal.signal(signal.SIGTERM,terminate);signal.signal(signal.SIGINT,terminate)
while not stop:
 try:
  while os.waitpid(-1,os.WNOHANG)[0]:pass
 except ChildProcessError:pass
 time.sleep(.2)
