# T03-R05 independent fixed R06 Ubuntu/Alpine acceptance

Required environment: `MESHSTRATA_PRODUCT_COMMIT=e39ec2f4ca23a9d5f4a08aba421f34b18c93e4bd`
and `PYTHONDONTWRITEBYTECODE=1`. Run each `execute.py --start N --end N` once,
serially. Never replay a failed product branch. No product build or modification.

| Case | Controller / first / middle / extra | History and dependency |
| --- | --- | --- |
| 1 A | Ubuntu / Alpine / Ubuntu / extra Ubuntu | Four published protocols, two/three hops, retained HTTP/SOCKS5; full lifecycle, exact task restart, offline expiry/delete; all references, live rebind, ordinary restart |
| 2 B | Alpine / Ubuntu / Alpine / extra Ubuntu | Same complete history; clients Ubuntu, at most one Alpine node kernel |
| 3 C | Ubuntu / Alpine / Ubuntu / extra Ubuntu | Original three-slot prefix; first three subscriptions removed while publications stay; fourth Hy2 then original extra HTTP TCP29443 / Hy2 UDP29443, then SOCKS5 |
| 4 D | Ubuntu / extra Ubuntu / Alpine / Ubuntu | Two identities share one complete suffix; explicit new policy Pin, real edit old-Pin409, third download/forward; independent cleanup, retained streams, final rebind/restart |
| 5 E | Alpine / extra Ubuntu / Alpine / Ubuntu | Same sharing in reverse Controller direction |

A/B ordinary TCP28443–28447, Hy2 UDP28446; extra TCP29444–29445,
Hy2 UDP29443. C ordinary TCP28443–28445/Hy2 UDP28446, all extra protocols
29443–29445. D/E ordinary TCP28443–28445/Hy2 UDP28446, extra SS-only
TCP29443–29445. Only exact loopback/peer/extra-public paths are preflighted.
Clients always Ubuntu. Alpine state is on /root, never tmpfs. New private0700
local roots `.local/meshstrata-t03-r05-<UTC>/`, exact remote roots
`/root/ms-t03-r05-<UTC>/`; no seed. No Go/Node installation or product rebuild.

Every stage records actual source bytes and SHA before execution. Local/remote
nine hashes, actual full dual-CLI commits and fixed Mihomo are verified before
transfer/after transfer/before removal. Read-only clock-skew RTT intervals,
OS/init/memory/OOM/PID/start/listeners/services/route/resolver/disk baseline
are collected anew. Info logs correlate publication/link/Pin/task stages.

Budgets remain cold55/review50/observation30/client24/cleanup90/expiry12 seconds.
Final three-node rebind has one90-second deadline from last archive response;
proof sampling does not extend it. Owned Unix SO_PEERCRED, kernel PID/start,
FD/inode and real TCP listen/UDP bind establish physical cleanup without stopping
kernel. Only after product release: ordinary Agent restart in downstream order,
no restored pool listener, exact history unchanged. stop-runtime is teardown only.

Revoked subscriptions use GET plus real cleanup receipts; only a DELETE actually
submitted by this invocation is replayed with the identical body/key. Publication
requests replay identical intent/task after acceptance; actual worker overlap is
reported only when observed. Old user Pin409 is explicit; no automatic Pin
upgrade or conflict retry. Natural timing does not replace R06 deterministic
component race/sender-order coverage.

Finish each case with stop-runtime, recorded-secret literal/JSON/base64/base64url/
hex/private material scan including preparation/failure/teardown, private log
archive, whitelisted DTO/stage export and exact owned-root removal after no own
PID/socket/listener remains. Then finalize.py, summarize.py, report.py (including final_local_scan.py) and exact
scan_delivery.py. Remote secret-pattern encodings are also retained only privately for the final local and delivery scans. Raw RPC/config/URLs/cookies/CSRF/host mapping stay private.
Zero recorded-pattern matches are not exhaustive proof of absence of disclosure.

Old files and failed outcomes remain unchanged. T02 protected untracked paths
are not read/run/deleted/staged. No SQL/state injections, host network/time/SSH
changes, persistent services, broad kill, product repair, new chats/subagents,
cross-chat messages, push or next phase. GUI URL/default TUN/IPv6/public DNS/
interface/business UDP/T07/capacity and fault expansion remain untested/deferred.

A retained fail: the first forward-history case left both auxiliary exits down
before concentrated cleanup. A real applied cleanup task failed verification and
remained pending at90s. Final archive/rebind was not reached. That original case,
source and result are preserved; it is never replayed. Independent B/C restore
the same auxiliary endpoint/auth and verify forwarding before cleanup. No unique
product root cause is inferred from A.

D holds the extra Ubuntu entry Agent offline while its new-policy identity DELETE
is unconfirmed; E holds the Alpine middle sender Agent offline after entry cleanup
and before route archive. Two-second offline windows plus owned listeners/Unix
peers and old identity streams prove kernels remain active. Both must retain the
new downstream listener, then converge automatically after ordinary Agent startup
within one original90-second budget. Persistent publication intents are replayed
unchanged after an ordinary Controller restart; old user-Pin409 remains explicit.

Actual recorded results: A fail, B pass, C pass, D fail, E pass (no replay).
D reached the third HTTPS download/forwarding and distinct Pin listeners, then
attempted archive before the offline entry DELETE cleanup confirmed. The product
correctly rejected DEPENDENCY_IN_USE. Original source/result are retained. Final
ci0 source now restores/waits entry cleanup before archive; that corrected branch
was not remotely rerun. E's middle-sender offline recovery completed normally.
C's raw topology descriptor inherited five-slot descriptive arrays; actual Agent
configs, preparation requests,40 probes and owned sockets used the original
three-slot pools. Export includes authoritative actualDeclaredNodePools and keeps
the original descriptor/error. A/B did not durably retain random idempotency-key
values; starts, full Pin, results and exact replay behavior remain. C/D/E retain
full private request bodies; E also retains complete private HTTP response bytes
before strict status validation. Unknown404 and unexpected409 still reject; the
finite offline selfcheck verifies response capture does not introduce retries.

Reports retain all failures and distinguish natural timing from R06 deterministic
component coverage. Final report commit is separate from fixed product commit.
No complete T03 acceptance or phase4 start follows this partial round.
