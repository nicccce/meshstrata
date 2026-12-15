package runtime

import (
	"context"
	"fmt"
	"reflect"

	"github.com/nicccce/meshstrata/agent/internal/authorization"
	"github.com/nicccce/meshstrata/agent/internal/mihomo"
	"github.com/nicccce/meshstrata/internal/control"
)

// TrafficSnapshot stays in the Agent. The caller aggregates these local
// connection counters before sending a report to the Controller.
type TrafficSnapshot struct {
	ProcessStart string
	Listeners    map[string]control.UsageIdentity
	Connections  []mihomo.UsageConnection
}

// ReadTraffic uses the same owned kernel, checkpoint, active authorization,
// Unix peer and post-read checks as the explicit active-usage query.
func (r *Runtime) ReadTraffic(ctx context.Context) (TrafficSnapshot, error) {
	var out TrafficSnapshot
	if !r.available() || !r.o.EnableV2 {
		return out, ErrUnavailable
	}
	if err := acquire(ctx, r.kernelGate); err != nil {
		return out, err
	}
	defer release(r.kernelGate)
	ctx, done := r.operation(ctx)
	defer done()
	kernel, ok := r.o.Kernel.(usageKernel)
	if !ok || r.urgent.Load() {
		return out, ErrUnavailable
	}
	state, pending, err := r.snapshotState(ctx)
	if err != nil || len(pending) != 0 {
		return out, ErrUnavailable
	}
	cp := state.Checkpoint
	if cp.Applied == nil || cp.Verified == nil || cp.Startup == nil || *cp.Applied != *cp.Verified || *cp.Startup != *cp.Verified || cp.Applied.Format != 2 {
		return out, ErrUnavailable
	}
	live, err := r.liveRender(ctx, state)
	if err != nil || live.v2 == nil {
		return out, ErrUnavailable
	}
	active := authorization.ActiveV2(state, *live.v2, authorization.Clock(state, r.o.Now()))
	if !reflect.DeepEqual(active, live.v2.Listeners) {
		return out, ErrUnavailable
	}
	status, err := r.o.Process.Status(ctx)
	if err != nil || !status.Running {
		return out, ErrUnavailable
	}
	start, err := processStart(status.PID)
	if err != nil || start == "" {
		return out, ErrUnavailable
	}
	known := make(map[string]bool, len(active))
	out.Listeners = make(map[string]control.UsageIdentity)
	for _, listener := range active {
		name := string(listener.Socket.ListenerID)
		known[name] = true
		if entry := listener.Entry; entry != nil {
			id := control.UsageIdentity{EntryID: entry.EntryID, IdentityID: entry.IdentityID, Generation: entry.Generation}
			if !id.Valid() {
				return TrafficSnapshot{}, ErrUnavailable
			}
			out.Listeners[name] = id
		}
	}
	if len(out.Listeners) > control.TrafficMaxRows {
		return TrafficSnapshot{}, ErrUnavailable
	}
	connections, err := kernel.UsageConnections(ctx, live.Candidate, status.PID)
	if err != nil {
		return TrafficSnapshot{}, ErrUnavailable
	}
	for _, connection := range connections {
		if !known[connection.ListenerID] {
			return TrafficSnapshot{}, ErrUnavailable
		}
	}
	after, err := r.o.Process.Status(ctx)
	latest, _, stateErr := r.snapshotState(ctx)
	end, startErr := processStart(status.PID)
	if err != nil || stateErr != nil || startErr != nil || start != end || after != status ||
		!reflect.DeepEqual(latest.Checkpoint, state.Checkpoint) || latest.RevocationEpoch != state.RevocationEpoch ||
		!reflect.DeepEqual(authorization.ActiveV2(latest, *live.v2, authorization.Clock(latest, r.o.Now())), active) ||
		r.urgent.Load() || authorization.Due(latest, authorization.Clock(latest, r.o.Now())) || ctx.Err() != nil {
		return TrafficSnapshot{}, ErrUnavailable
	}
	out.ProcessStart = fmt.Sprintf("%d/%s", status.PID, start)
	out.Connections = connections
	return out, nil
}
