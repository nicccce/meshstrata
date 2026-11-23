# R04 bounded observation clock tolerance

The product accepts an authenticated inventory or egress observation up to one
second ahead of Controller time. Older freshness limits and absolute expiry,
original TTL limits, current session/revision/DNS/target/probe/interface checks
remain in force. No sleep, timestamp rewriting, host-clock adjustment, wire
change, schema change or grant-expiry extension is introduced.

`TestObservationClockSkewPersistence` uses the real gateway/SQLite store and
checks +5ms/+1s, >1s refusal, stale/expired/oversized TTL and stale binding refusal.
See `documents/backend-delivery/R04.md` for actual red/green evidence.

After the reviewed product and evidence are committed:

```
bash scripts/integration/r04/build.sh /absolute/path/to/locked-mihomo
```

The script holds the backend lock, refuses tracked changes/existing output,
builds static embedded-frontend CLIs with the full commit, verifies their real
versions and nine artifact hashes, and preserves all previous releases.
Cross-host acceptance belongs to a separately dispatched T03-R02 case set.
Artifact availability is not a claim that those tests ran or passed.
