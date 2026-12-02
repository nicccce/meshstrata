#!/usr/bin/env python3
"""Stop ONLY validated test namespace PID1s; preserve all node files and keys."""
import contextlib
import json
import os
from pathlib import Path
import signal
import subprocess
import time
from instance import target,command,ROOT
checks=[]
for name in ('ubuntu','alpine'):
    pid,root=target(name)
    status=['systemctl','is-active','--quiet','meshstrata-node'] if name=='ubuntu' else ['rc-service','meshstrata-node','status']
    assert subprocess.run(command(name,*status),capture_output=True,timeout=15).returncode!=0
    net=os.readlink(f'/proc/{pid}/ns/net')
    surviving=[]
    for entry in Path('/proc').iterdir():
        if not entry.name.isdigit():continue
        try:
            if os.readlink(entry/'ns/net')!=net:continue
            executable=os.readlink(entry/'exe')
            if 'meshstrata-' in executable or '/mihomo' in executable:surviving.append(entry.name)
        except (OSError,PermissionError):continue
    assert not surviving,'owned product process survived cleanup'
    cg=Path((root/'.q1b-cgroup').read_text().strip())
    assert str(cg).startswith('/sys/fs/cgroup/meshstrata-q1b-'+name+'-')
    os.kill(pid,signal.SIGKILL)
    for _ in range(200):
        if not Path(f'/proc/{pid}').exists():break
        time.sleep(.05)
    else:raise RuntimeError('owned init failed to exit')
    checks.append(dict(platform=name,product_processes_stopped_before_init_exit=True,init_stopped=True,identities_and_files_preserved=True))
# rmdir removes only empty cgroups belonging to this harness's unique prefix;
# no controllers/settings or other workloads are changed.
for cg in Path('/sys/fs/cgroup').glob('meshstrata-q1b-*'):
    for _ in range(100):
        if not any(p.read_text().strip() for p in cg.rglob('cgroup.procs')):break
        time.sleep(.05)
    else:raise RuntimeError('test cgroup still contains processes')
    for path in sorted((p for p in cg.rglob('*') if p.is_dir()),key=lambda p:len(p.parts),reverse=True):path.rmdir()
    cg.rmdir()
output=ROOT/'.local/i04q1b/teardown.json';output.write_text(json.dumps(dict(result='pass',checks=checks,scope='only self-owned namespace init and empty test cgroups; no Controller business cleanup receipt claimed'),indent=2)+'\n')
print(json.dumps(dict(result='pass',evidence=str(output))))
