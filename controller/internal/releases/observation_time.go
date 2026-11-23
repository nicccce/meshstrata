package releases

import "time"

// Independent Agent and Controller clocks may differ by a few milliseconds.
// Permit a bounded lead without rewriting the reported observation/expiry or
// relaxing stale, expired, session, revision, DNS, and target checks.
const observationClockSkewTolerance = time.Second
