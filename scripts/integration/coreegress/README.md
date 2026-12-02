# Local B16 egress-recovery acceptance

Read RESULT.md and `.local/coreegress/run1/acceptance-result.json` first. The retained first case is a product breakpoint; the second case covers only nonterminal pending recovery. No product files, historical reports, or databases are edited by these fixtures.

Use a new private run path, never the retained `run1`. The following preparation requires the normal tool approval for cgroup and network/PID/mount namespaces. It uses only a private loopback network, no OS root copies, no host routes/DNS/TUN, no external targets.

```bash
python3 -B scripts/integration/coreegress/prepare.py /root/meshstrata/.local/coreegress/repro2
python3 -B scripts/integration/coreegress/manage.py start /root/meshstrata/.local/coreegress/repro2 server
```

From the repository root, use this runner to enter the validated owned namespace and cgroup. Set `case_name`/`down_seconds` to `closed1`/90 for the failed-task branch, or `early2`/5 for the qualified pending control. Run serially and retain a new output name. The normal program logs and HTTP bodies are private; the console prints only progress and result types.

```python
import os, pathlib, subprocess, sys
sys.path.insert(0, 'scripts/integration/coreegress')
from environment import owned, target, command
run, ram = owned(pathlib.Path('/root/meshstrata/.local/coreegress/repro2'))
pid, cg = target(run, 'server')
(cg / 'memory.max').write_text(str(384 << 20))
(cg / 'pids.max').write_text('192')
case_name, down_seconds = 'closed1', 90
def child():
    (cg / 'cgroup.procs').write_text(str(os.getpid()))
with (run / (case_name + '-console.log')).open('xb') as log:
    p = subprocess.Popen(command(run, 'server', 'python3', '-B',
        '/root/meshstrata/scripts/integration/coreegress/run.py', str(run),
        '--name', case_name, '--mode', 'closed', '--down-budget', str(down_seconds)),
        preexec_fn=child, stdout=log, stderr=log)
    p.wait()
    print('case_exit', p.returncode)
```

After all measurements, stop the namespace even when a product cleanup receipt remains pending. Do not count tool shutdown as business confirmation.

```bash
python3 -B scripts/integration/coreegress/manage.py stop /root/meshstrata/.local/coreegress/repro2 server
```

`finalize.py` exports the original run1 evidence, including its independent same-window old-task receipt, host-before/after audit and protected-history checks. It is an exporter of that retained audit bundle; a fresh reproduction should retain its own API timeline and cleanup/host evidence before constructing an equivalent report. The current run.py preserves all historical cleanup task IDs in API sampling and does not need the original manual sampler correction.
