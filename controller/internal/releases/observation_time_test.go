package releases

import (
	"net/netip"
	"testing"
	"time"

	"github.com/nicccce/meshstrata/controller/internal/stage3"
	"github.com/nicccce/meshstrata/controller/internal/storage/dbgen"
	"github.com/nicccce/meshstrata/internal/control"
	"github.com/nicccce/meshstrata/internal/domain"
)

// Use the real gateway and SQLite store: a small remote clock lead must not
// discard a valid probe, and tolerating it must not rewrite or extend its TTL.
func TestObservationClockSkewPersistence(t *testing.T) {
	for _, offset := range []time.Duration{5 * time.Millisecond, time.Second} {
		t.Run(offset.String(), func(t *testing.T) {
			j := jointFor(t, 1)
			var node domain.ID
			for node = range j.reports {
			}
			session := idFor(t, "session")
			j.s.options.V2Session = func(domain.ID) V2Session {
				return V2Session{SessionID: string(session), RecoveryFormat: 2}
			}
			ctx := control.WithSession(j.ctx, session)
			inventory := j.reports[node]
			inventory.ObservedAt = j.now.Add(offset)
			inventory.ExpiresAt = inventory.ObservedAt.Add(time.Minute)
			must(t, j.s.RecordInventory(ctx, inventory))
			probe := netip.MustParseAddrPort("203.0.113.20:443")
			j.s.options.EgressProbes = []netip.AddrPort{probe}
			target := control.EgressTarget{NodeID: node, Type: "socks5", Host: "203.0.113.10", DialIP: "203.0.113.10", Port: 1080}
			pin, err := j.egress.SaveTarget(j.ctx, domain.Mutation{IdempotencyKey: "skew-target"}, stage3.EgressTargetInput{Name: "skew target", Spec: target})
			must(t, err)
			observation := EgressObservation{NodeID: node, NodeRevision: inventory.NodeRevision, DNS: inventory.DNS.Pin, Target: pin, Interface: "eth0", SourceIP: netip.MustParseAddr("192.0.2.1"), Probe: probe, ObservedAt: inventory.ObservedAt, ExpiresAt: inventory.ExpiresAt}
			must(t, j.s.RecordEgressObservation(ctx, observation))
			must(t, j.store.Read(j.ctx, func(q *dbgen.Queries) error {
				stored, err := q.I03Inventory(j.ctx, string(node))
				if err != nil {
					return err
				}
				if stored.ObservedAt != stamp(inventory.ObservedAt) || stored.ExpiresAt != stamp(inventory.ExpiresAt) {
					t.Fatal("inventory clock tolerance changed the observation window")
				}
				return nil
			}))
			var observed, expires string
			must(t, j.raw().QueryRow("SELECT observed_at,expires_at FROM i03_egress_observations WHERE node_id=? AND target_digest=?", string(node), pin.Digest).Scan(&observed, &expires))
			if observed != stamp(observation.ObservedAt) || expires != stamp(observation.ExpiresAt) {
				t.Fatal("egress clock tolerance changed the observation window")
			}

			invalid := []struct {
				name string
				edit func(*EgressObservation)
			}{
				{"beyond-future-limit", func(v *EgressObservation) { v.ObservedAt = j.now.Add(time.Second + time.Nanosecond) }},
				{"expired", func(v *EgressObservation) { v.ExpiresAt = j.now }},
				{"stale", func(v *EgressObservation) { v.ObservedAt = j.now.Add(-time.Minute - time.Nanosecond) }},
				{"extended-ttl", func(v *EgressObservation) { v.ExpiresAt = v.ObservedAt.Add(2*time.Minute + time.Nanosecond) }},
				{"node-revision", func(v *EgressObservation) { v.NodeRevision++ }},
				{"dns-pin", func(v *EgressObservation) { v.DNS.Revision++ }},
				{"target-pin", func(v *EgressObservation) { v.Target.Revision++ }},
			}
			for _, test := range invalid {
				v := observation
				test.edit(&v)
				if err := j.s.RecordEgressObservation(ctx, v); err == nil {
					t.Fatalf("clock tolerance admitted %s egress evidence", test.name)
				}
			}
			oldSession := control.WithSession(j.ctx, idFor(t, "session"))
			if err := j.s.RecordEgressObservation(oldSession, observation); err == nil {
				t.Fatal("clock tolerance admitted an old session")
			}
			if err := j.s.RecordInventory(oldSession, inventory); err == nil {
				t.Fatal("clock tolerance admitted old-session inventory")
			}
			for _, test := range []struct {
				name string
				edit func(*InventoryReport)
			}{
				{"beyond-future-limit", func(v *InventoryReport) { v.ObservedAt = j.now.Add(time.Second + time.Nanosecond) }},
				{"expired", func(v *InventoryReport) { v.ExpiresAt = j.now }},
				{"stale", func(v *InventoryReport) { v.ObservedAt = j.now.Add(-5*time.Minute - time.Nanosecond) }},
				{"extended-ttl", func(v *InventoryReport) { v.ExpiresAt = v.ObservedAt.Add(10*time.Minute + time.Nanosecond) }},
				{"node-revision", func(v *InventoryReport) { v.NodeRevision++ }},
			} {
				v := inventory
				test.edit(&v)
				if err := j.s.RecordInventory(ctx, v); err == nil {
					t.Fatalf("clock tolerance admitted %s inventory", test.name)
				}
			}
			var count int
			must(t, j.raw().QueryRow("SELECT count(*) FROM i03_egress_observations").Scan(&count))
			if count != 1 {
				t.Fatal("rejected evidence changed the store")
			}
		})
	}
}
