package runtime

import (
	"context"
	"github.com/nicccce/meshstrata/agent/internal/mihomo"
	"github.com/nicccce/meshstrata/internal/control"
	"github.com/nicccce/meshstrata/internal/controltest"
	"github.com/nicccce/meshstrata/internal/domain"
	"testing"
	"time"
)

type usageFake struct {
	*fakeKernel
	rows []mihomo.UsageConnection
	hook func()
}

func (k *usageFake) UsageConnections(context.Context, mihomo.Candidate, int) ([]mihomo.UsageConnection, error) {
	if k.hook != nil {
		k.hook()
	}
	return k.rows, nil
}
func TestUsageCurrentBindingEmptyUnknownAndGeneration(t *testing.T) {
	chain := controltest.Chain()
	b := chain[2]
	auth := *chain[0].Listeners[0].Entry
	b.Listeners[0].Internal = nil
	b.Listeners[0].Entry = &auth
	f := newNodeFixture(t, b.NodeID)
	auth.ExpiresAt = f.now.Add(time.Hour)
	v2Options(f)
	k := &usageFake{fakeKernel: f.kernel}
	f.opts.Kernel = k
	r := launch(t, f.opts)
	if out, err := r.Execute(context.Background(), f.v2Command(b)); err != nil || out.Verification != domain.Verified {
		t.Fatal(out, err)
	}
	q := control.UsageRequest{ID: testID("query", 4), Deadline: time.Now().Add(5 * time.Second), Entries: []control.UsageIdentity{{EntryID: auth.EntryID, IdentityID: auth.IdentityID, Generation: auth.Generation}}}
	get := func() control.UsageEntry {
		t.Helper()
		out, err := r.QueryUsage(context.Background(), q)
		if err != nil || !out.Matches(q) {
			t.Fatal(out, err)
		}
		return out.Entries[0]
	}
	k.hook = func() {
		if err := r.save(context.Background(), func(s *control.DurableState) error { s.ClockFloor = s.ClockFloor.Add(time.Millisecond); return nil }); err != nil {
			t.Fatal(err)
		}
	}
	row := get()
	if row.State != "available" || row.Stats == nil || row.Stats.Connections != "0" {
		t.Fatal("empty", row)
	}
	k.rows = []mihomo.UsageConnection{{ID: "not forwarded", ListenerID: string(b.Listeners[0].Socket.ListenerID), Stats: control.UsageStats{Connections: "1", Uploaded: "9007199254740993", Downloaded: "7", Total: "9007199254741000"}}}
	if row = get(); row.Stats == nil || row.Stats.Uploaded != "9007199254740993" {
		t.Fatal("precision", row)
	}
	k.hook = func() { r.interrupt(errRestricted) }
	if row = get(); row.State != "unavailable" || row.Reason != "binding_unverified" || row.Stats != nil {
		t.Fatal("authorization changed during sample", row)
	}
	k.hook = nil
	q.Entries[0].Generation++
	if row = get(); row.State != "unavailable" || row.Stats != nil {
		t.Fatal("generation leak", row)
	}
	q.Entries[0].Generation--
	k.rows[0].ListenerID = "foreign"
	if row = get(); row.Reason != "unattributed_connections" || row.Stats != nil {
		t.Fatal("foreign listener", row)
	}
	k.rows = nil
	f.clock.set(auth.ExpiresAt)
	if row = get(); row.State != "unavailable" || row.Stats != nil {
		t.Fatal("expired zero", row)
	}
}
