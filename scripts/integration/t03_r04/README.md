# T03-R04 single Alpine Controller reverse full history

Required: `MESHSTRATA_PRODUCT_COMMIT=d1d49dd474bee28787f251514078910d1f375b73`
and `PYTHONDONTWRITEBYTECODE=1`. Run `execute.py --start 1 --end 1` exactly once.
The only case is `r01-reverse-history`, Alpine Controller, Ubuntu first node,
Alpine second ordinary node, independent extra Ubuntu node, all actual clients
on Ubuntu. R03 history ordering, retained routes/subscriptions and lifecycle
are unchanged. No short substitute, product edits, SQL, build, replay,
subagents, chats, messages, host network/time edits or next phase.

Ordinary TCP28443–28447, Hy2 UDP28446; extra Ubuntu TCP29444–29445,
Hy2 UDP29443. Required loopback/bidirectional/self-public preflight only.
No seed is created or reused for this single case. Both hosts verify nine
SHA/COMMIT and actual full dual CLI versions before/after transfer and before
root removal. Source bytes and manifest are saved before every stage,
including the first preflight. Initial cookie/CSRF, append-only request starts
and raw TLS/HTTP/RPC remain private under 0700/0600 ignored evidence.

Copied explicitly from the committed R03 helpers; those bytes remain intact.
Read-only dependencies: T03 worker/transport/restart and I03-C CLI helpers.
Evidence additions capture normal route/publication/task/entry DTOs before
archive, immediately after archive and after bounded rebind wait; owned Unix
/proxies authenticates SO_PEERCRED PID, with PID/start/FD/inode socket facts.
Startup -f only identifies provenance, not current runtime configuration.
Missing public retiring-link state is an evidence limit, not a root cause.
55/50/30/90s, client24s, offline refusal12s limits remain unchanged.

After run: final_local_scan.py, summarize.py, scan_delivery.py. Only safe
allowlisted DTO/code/path/Pin/ID/hash fields may enter the public report.
Normal stop-runtime teardown is separate from product cleanup acceptance.
Exact owned roots are removed after no live owned PID/socket; original host
identity/listener/service/route/resolver/OOM preserved. Old reports and T02
protected paths remain unchanged; commit only this delivery locally, no push.

The initial Ubuntu artifact verification succeeded, then a helper occurrence-count
assertion stopped preparation before probes/product. The invalid helper result
and original bytes are retained. `--resume-invalid-prepare` only resumes the
unexecuted Alpine transfer after a recorded correction, requiring no network
or product state. It cannot replay any network or product case. CLI versions
are parsed by JSON commit/component fields. This is not a product failure.
