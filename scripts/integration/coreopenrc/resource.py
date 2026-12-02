#!/usr/bin/env python3
"""Small owner-scoped free-space sampler; no quota or host policy changes."""
import pathlib,sys,json,os,time
sys.dont_write_bytecode=True
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[3]/'scripts/integration/coredeploy'))
from environment import owned
run,ram=owned(pathlib.Path(sys.argv[1]));out=pathlib.Path(sys.argv[2]).resolve();assert out.parent==ram and out.is_dir();rows=[];start=time.monotonic()
while time.monotonic()-start<600:
 row=dict(epoch=time.time(),tmp_free=os.statvfs(ram).f_bavail*os.statvfs(ram).f_frsize,root_available=os.statvfs('/').f_bavail*os.statvfs('/').f_frsize,mem_available_kib=int(next(x.split()[1]for x in pathlib.Path('/proc/meminfo').read_text().splitlines()if x.startswith('MemAvailable:'))));rows.append(row)
 with(out/'resource-samples.jsonl').open('a')as f:f.write(json.dumps(row)+'\n')
 if(out/'result.json').exists():break
 time.sleep(.2)
(out/'resource-summary.json').write_text(json.dumps(dict(samples=len(rows),minimum_tmp_free_bytes=min(r['tmp_free']for r in rows),maximum_tmp_used_bytes=os.statvfs(ram).f_blocks*os.statvfs(ram).f_frsize-min(r['tmp_free']for r in rows),sampled_seconds=time.monotonic()-start,scope='sampler starts at cold-backup phase; not full initial boot peak'),indent=2))
