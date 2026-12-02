#!/usr/bin/env python3
import json,os,sys,tempfile,time,hashlib
from pathlib import Path
sys.dont_write_bytecode=True
from environment import ROOT
run=Path(sys.argv[1]).resolve();assert run.parent==ROOT/'.local/coreegress'and not run.exists();os.umask(0o077);run.parent.mkdir(mode=0o700,exist_ok=True);run.mkdir(mode=0o700);ram=Path(tempfile.mkdtemp(prefix='meshstrata-coreegress-',dir='/tmp'));owner=dict(purpose='controlled egress-outage cleanup increment, readonly B16 roles, no host DNS/TUN/network edits',ram=str(ram),created_utc=time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()));(run/'owner.json').write_text(json.dumps(owner,indent=2));(ram/'owner.json').write_bytes((run/'owner.json').read_bytes())
from environment import budget
proof=budget(run);proof['root_free']=os.statvfs(ROOT).f_bavail*os.statvfs(ROOT).f_frsize;proof['memory']={s.split(':')[0]:s.split(':')[1].strip()for s in Path('/proc/meminfo').read_text().splitlines()if s.startswith(('MemAvailable:','SwapFree:'))};(run/'resources-before.json').write_text(json.dumps(proof,indent=2));print('private DNS workspace reserved; no OS roots or binaries copied')
