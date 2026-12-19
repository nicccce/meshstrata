package runtime

import (
	"context"
	"reflect"

	"github.com/nicccce/meshstrata/agent/internal/authorization"
	"github.com/nicccce/meshstrata/agent/internal/mihomo"
	"github.com/nicccce/meshstrata/internal/control"
)

type usageKernel interface {
	UsageConnections(context.Context, mihomo.Candidate, int) ([]mihomo.UsageConnection, error)
}

// QueryUsage runs only on demand, under the same gate as activation/recovery.
// It never reads Candidate as if applied or counts the historical binding ledger.
func (r *Runtime) QueryUsage(ctx context.Context, q control.UsageRequest) (control.UsageSnapshot, error) {
	if !q.Valid() || !r.available() || !r.o.EnableV2 {
		return control.UsageSnapshot{}, ErrUnavailable
	}
	ctx, cancel := context.WithDeadline(ctx, q.Deadline)
	defer cancel()
	if err := acquire(ctx, r.kernelGate); err != nil {
		return control.UsageSnapshot{}, err
	}
	defer release(r.kernelGate)
	ctx, done := r.operation(ctx)
	defer done()
	out := control.UsageSnapshot{StartedAt: r.o.Now().UTC(), Entries: make([]control.UsageEntry, len(q.Entries))}
	for i, id := range q.Entries {
		out.Entries[i] = control.UsageEntry{UsageIdentity: id, State: "unavailable", Reason: "binding_unverified"}
	}
	finish := func(reason string) (control.UsageSnapshot, error) {
		out.FinishedAt = r.o.Now().UTC()
		if err := ctx.Err(); err != nil {
			if context.Cause(ctx) != errRestricted {
				return control.UsageSnapshot{}, err
			}
			// A restriction invalidates all counters sampled during the query.
			reason = "binding_unverified"
		}
		if reason != "" {
			for i := range out.Entries {
				out.Entries[i].State = "unavailable"
				out.Entries[i].Reason = reason
				out.Entries[i].Stats = nil
			}
		}
		return out, nil
	}
	kernel, ok := r.o.Kernel.(usageKernel)
	if !ok || r.urgent.Load() {
		return finish("runtime_unavailable")
	}
	s, pending, err := r.snapshotState(ctx)
	if err != nil || len(pending) > 0 {
		return finish("binding_unverified")
	}
	cp := s.Checkpoint
	if cp.Applied == nil || cp.Verified == nil || cp.Startup == nil || *cp.Applied != *cp.Verified || *cp.Startup != *cp.Verified || cp.Applied.Format != 2 {
		return finish("binding_unverified")
	}
	live, err := r.liveRender(ctx, s)
	if err != nil || live.v2 == nil {
		return finish("binding_unverified")
	}
	now := authorization.Clock(s, r.o.Now())
	active := authorization.ActiveV2(s, *live.v2, now)
	if !reflect.DeepEqual(active, live.v2.Listeners) {
		return finish("binding_unverified")
	}
	status, err := r.o.Process.Status(ctx)
	if err != nil || !status.Running {
		return finish("runtime_unavailable")
	}
	byListener := map[string]int{}
	known := map[string]bool{}
	for _, l := range active {
		name := string(l.Socket.ListenerID)
		known[name] = true
		if l.Entry == nil {
			continue
		}
		for i, id := range q.Entries {
			if id.EntryID == l.Entry.EntryID && id.IdentityID == l.Entry.IdentityID && id.Generation == l.Entry.Generation {
				if _, dup := byListener[name]; dup {
					return finish("binding_unverified")
				}
				byListener[name] = i
				z := control.UsageZero()
				out.Entries[i].State = "available"
				out.Entries[i].Reason = ""
				out.Entries[i].Stats = &z
			}
		}
	}
	records, err := kernel.UsageConnections(ctx, live.Candidate, status.PID)
	if err != nil {
		return finish("snapshot_unavailable")
	}
	for _, c := range records {
		if !known[c.ListenerID] {
			return finish("unattributed_connections")
		}
		if i, ok := byListener[c.ListenerID]; ok {
			row := &out.Entries[i]
			if row.Stats == nil {
				continue
			}
			sum, ok := control.UsageSum(*row.Stats, c.Stats)
			if !ok {
				row.State = "unavailable"
				row.Reason = "counter_overflow"
				row.Stats = nil
			} else {
				row.Stats = &sum
			}
		}
	}
	// Receipt acknowledgements and the monotonic clock floor may advance the
	// durable CAS revision without changing the running authorization. Fence the
	// actual checkpoint/epoch/active bindings, never the unrelated whole revision.
	after, err := r.o.Process.Status(ctx)
	latest, _, se := r.snapshotState(ctx)
	if err != nil || se != nil || after != status || !reflect.DeepEqual(latest.Checkpoint, s.Checkpoint) || latest.RevocationEpoch != s.RevocationEpoch || !reflect.DeepEqual(authorization.ActiveV2(latest, *live.v2, authorization.Clock(latest, r.o.Now())), active) || r.urgent.Load() || authorization.Due(latest, authorization.Clock(latest, r.o.Now())) {
		return finish("binding_unverified")
	}
	return finish("")
}
