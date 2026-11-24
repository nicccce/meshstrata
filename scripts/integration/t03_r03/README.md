# T03-R03 fixed R05 release independent remote retest

Required environment: `MESHSTRATA_PRODUCT_COMMIT=d1d49dd474bee28787f251514078910d1f375b73`
and `PYTHONDONTWRITEBYTECODE=1`. Run `execute.py --start N --end N` once per
case, serially. Each case makes fresh local/remote private state, preflights all
required endpoints, verifies nine artifact hashes and actual CLI versions,
executes bounded ordinary HTTPS/CLI/mTLS/worker/Mihomo traffic, scans, archives,
checks original host identity/network state and removes only its owned root.
After all cases run `seed_cleanup.py`, `final_local_scan.py`, `summarize.py`, then
`scan_delivery.py`. No product builds, mutations, SQL, host network/time changes,
T02 access, delegation, next stage, or case replay.

| Case | Controller / first node | Scenario | Layout |
| --- | --- | --- | --- |
| r01-correct | Alpine / Ubuntu | fresh correct-first SOCKS5/current/echo/auth/traffic/stop | focused |
| r02-correct | Ubuntu / Alpine | same | focused |
| r03-sequence | Alpine / Ubuntu | HTTP cleanup/archive → wrong/new SOCKS5 Pin/current/runtime/history | focused |
| r04-sequence | Ubuntu / Alpine | same | focused |
| r05-restart | Alpine / Ubuntu | Node Default prepared/task/confirmed; original facts across both restarts | focused |
| r06-restart | Ubuntu / Alpine | same | focused |
| r07-history-prefix | Ubuntu / Alpine | four protocols/wrongpin, retained two/three-hop and HTTP/SOCKS5; then cleanup | original |
| r08-history-five-slot | Ubuntu / Alpine | full retained history through provider/renew/readd/rules/restart/offline expiry/delete | five-slot |
| r09-history-five-slot | Alpine / Ubuntu | same, actual clients on Ubuntu for memory budget | five-slot |
| r10-sharing | Ubuntu / three nodes | shared suffix/full policy Pin isolation/reference cleanup | sharing |
| r11-sharing | Alpine / three nodes | same | sharing |

Focused/original ordinary TCP28443–28445, Hy2 UDP28446. Original extra Ubuntu
all protocols29443–29445 deliberately retains the old HTTP TCP29443 / Hy2
UDP29443 coexistence prefix; it ends before the known three-slot capacity limit.
Full history ordinary TCP28443–28447, dedicated Hy2 UDP28446; extra Ubuntu
TCP29444–29445 / dedicated Hy2 UDP29443. Sharing ordinary three-slot pool;
extra Ubuntu SS2022 only TCP29443–29445. No 28448+ or 29446+ probes or pools.

Third node always Ubuntu, with separate ID/state/socket/pool; Alpine uses /root,
with at most one node kernel. Full reverse-history client location is explicitly
recorded; all three product nodes and retained subscriptions/routes stay intact.
Obsolete client kernels stop only after their rejection is proved. Cold55s,
route review50s, total observation30s (known scheduling states only), native
client24s, real confirmation/cleanup90s and offline expiry refusal12s unchanged.

Sources derive from retained T03-R02 copies, with unique R03 roots/index/seed
and exact new product/hash bindings. The ordinary T03 wire/transport/worker and
I03-C helpers remain explicit read-only dependencies. Case stages directly save
actual source bytes and SHA before work, including first preflight/prepare.
The executed seed cleanup has an earlier direct source snapshot, but its own
separate stage label was omitted; the report preserves that provenance limit.
Startup config is not proof of live runtime: owned Unix API /proxies requires
SO_PEERCRED PID, and actual sockets use PID/FD/inode ownership. SS declarations
and socket facts are retained separately. Business UDP remains not_checked.
Raw RPC, configs, URLs, initial cookies/CSRF and other secrets remain 0700/0600
under ignored local evidence. Literal/JSON/base64/base64url/hex/private material
scans precede delivery. Old reports/tools and all failed outcomes remain intact.
