# T03-R02 fixed R04 release independent remote retest

Explicit `MESHSTRATA_PRODUCT_COMMIT=805d79e2c0c9869f55977da6bc8812dfd79b58e3`
and `PYTHONDONTWRITEBYTECODE=1` are mandatory. No product builds or mutations,
SQL, host routing/DNS/firewall/clock changes, T02 access, delegation or next stage.
`base.py` is a clearly retained copy of T03 `run.py`, changing only test port
configuration; the normal wire/CLI/worker helpers are reused by explicit path.
`run.py` derives from T03-R01, records initial session secrets, and requires
observed_at to change after reconnect. Original tools and reports remain intact.

| Phase | Controller / first node | Scenario | Layout |
| --- | --- | --- | --- |
| r01-observe | Alpine / Ubuntu | cold55s, wrong/new Pin, refresh, fresh reconnect55s | focused |
| r02-observe | Ubuntu / Alpine | same | focused |
| r03-correct | Alpine / Ubuntu | correct-first SOCKS5/current30s/echo/negative auth/traffic/stop | focused |
| r04-correct | Ubuntu / Alpine | same | focused |
| r05-sequence | Alpine / Ubuntu | HTTP cleanup90s/archive → SOCKS5 wrong/new Pin/current30s, no stale policy | focused |
| r06-sequence | Ubuntu / Alpine | same | focused |
| r07-restart | Alpine / Ubuntu | Node Default prepared/task/confirmed90s, exact original facts, retained/new traffic | focused |
| r08-restart | Ubuntu / Alpine | same | focused |
| r09-history-original | Ubuntu / Alpine | R01 r09 complete original order, stop at first failure | original |
| r10-history-expanded | Ubuntu / Alpine | complete R03 all history incl offline expiry12s/delete90s | expanded |
| r11-history-expanded | Alpine / Ubuntu | same | expanded |
| r12-sharing | Ubuntu / three nodes | suffix sharing, Pin isolation, active Pin retention/last reference port release | sharing |
| r13-sharing | Alpine / three nodes | same | sharing |

Third node always Ubuntu with separate state/socket/pool; Alpine at most one node
kernel. Focused single-node cases use the original ordinary three-port pool. Expanded
history/sharing ordinary TCP28447–28455, dedicated Hy2 UDP28446; extra Ubuntu
TCP29444–29452, dedicated Hy2 UDP29443. Original ordinary TCP28443–45,
Hy2 UDP28446; extra all protocols29443–45. Their differences do not prove an
original failure's unique cause. Client actual TCP bound24s, route review50s,
observation total30s (only known BUSY/BACKOFF/UNAVAILABLE admission retries),
publication/confirmation/cleanup90s, offline refusal12s are unchanged.

`execute.py` creates one fresh preflight/root per case, verifies nine hashes and
CLI full commit before/after transfer, inventories timezone offset/OS/services/
PID identity/ports/memory/OOM/disk/route/resolver, probes only required endpoints,
executes once, then scans/archives and audits/removes the exact owned root.
Network prerequisite failure blocks that case; no product retries or widened
bounds. Source hashes/snapshots are per phase; final source hashes are separate.
Raw mappings, configurations, RPCs, cookies/CSRF and capabilities are private
0700/0600 only. Public reports whitelist safe IDs/stages/codes and SHA values.

Before any product phase started, port review separated regular expanded TCP
from the Hy2 numeric port entirely (28447–55 vs28446) and increased both TCP
pools to nine. Focused cases preflight only the original pool they actually use.
A private before/after SHA record retains this pre-execution test correction.
The temporary artifact seed contains only the ten fixed release files and is
verified on every case copy; its exact root is audited/removed after all cases.

Before either sharing case began, expanded-history preflight proved TCP28447–55
blocked both ways and TCP29446–52 blocked Alpine→Ubuntu. Both history cases
retain blocked status, without product replay. Sharing needs only two internal
ports per regular node and three entry ports: it uses regular TCP28443–45 /
Hy2 UDP28446, and extra Ubuntu TCP29443–45 with **only SS2022 declared** on
that extra node (no Hy2 socket/pool there). All actually used transports are
therefore disjoint; this is not the expanded nine-port full-history layout.
Its necessary paths are independently preflighted in each new sharing root.
