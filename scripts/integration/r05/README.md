# R05 inventory admission and explicit SS UDP

R05 keeps the R04 one-second clock tolerance. Before a one-shot egress probe is
admitted, current node inventory is required; missing/stale/expired/wrong-DNS
inventory returns the existing OBSERVATION_UNAVAILABLE state before credential
opening or slot consumption. Clients may retry only within their original
budget. Inventory collection itself is not gated by inventory availability.

The SS listener serializer explicitly writes `udp:false` for TCP-only service.
The locked Mihomo defaults SS UDP to true if this field is absent. Other
protocol output shapes and enabled SS UDP semantics stay unchanged.

The real SQLite/AEAD HTTP admission regression mocks only control delivery;
actual mTLS, current evidence and forwarding require independent remote tests.
The serializer regression covers both false and true.

Build-host locked-kernel test (no remote hosts, routes, DNS or TUN changes):

```
python3 scripts/integration/r05/udp_contract.py --mihomo /absolute/path/to/locked-mihomo
```

This renders through the actual Go producer, holds an owned UDP socket, compares
legacy field omission with the current explicit flag, verifies TCP ownership by
PID/FD/inode, then stops exact owned processes and scans secret encodings.
Raw configs/logs stay in private ignored directories. This socket regression
does not claim business UDP support or replace an end-to-end traffic test.

After reviewed sources/evidence are committed, `build.sh LOCKED_MIHOMO` creates
separate immutable full-commit static CLI artifacts with nine hash checks.
See R05.md and T03-R03 for actual execution; available scripts are not passes.
