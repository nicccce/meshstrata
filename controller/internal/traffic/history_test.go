package traffic

import (
	"context"
	"testing"
	"time"

	"github.com/nicccce/meshstrata/controller/internal/storage"
	"github.com/nicccce/meshstrata/controller/internal/storage/dbgen"
	"github.com/nicccce/meshstrata/internal/control"
	"github.com/nicccce/meshstrata/internal/domain"
)

func TestTrafficReportDeduplicationAndCoverage(t *testing.T) {
	ctx := context.Background()
	db, err := storage.Open(ctx, t.TempDir())
	if err != nil {
		t.Fatal(err)
	}
	defer db.Close()
	now := time.Now().UTC()
	const active = domain.ID("node_00000000000000000000000000000001")
	const unsampled = domain.ID("node_00000000000000000000000000000002")
	if err := db.Write(ctx, func(q *dbgen.Queries) error {
		for _, id := range []domain.ID{active, unsampled} {
			if err := q.CreateNode(ctx, dbgen.CreateNodeParams{ID: string(id), Name: string(id), ConnectionMode: "direct",
				Role: "node", ControlAddress: "127.0.0.1", UpdatedAt: stamp(now)}); err != nil {
				return err
			}
		}
		return nil
	}); err != nil {
		t.Fatal(err)
	}
	s := New(db)
	slot := control.TrafficSlot(now)
	received, transmitted := uint64(1<<34)+37, uint64(1<<33)+91
	baseline := control.TrafficReport{Slot: slot - 1, NetworkOK: true, Interfaces: []control.TrafficInterface{{Name: "eth0"}}, Entries: []control.TrafficEntry{}}
	if err := s.Record(ctx, active, baseline); err != nil {
		t.Fatal(err)
	}
	r := control.TrafficReport{Slot: slot, NetworkOK: true, Interfaces: []control.TrafficInterface{{Name: "eth0", ReceivedBytes: &received, TransmittedBytes: &transmitted}}, Entries: []control.TrafficEntry{}}
	if err := s.Record(ctx, active, r); err != nil {
		t.Fatal(err)
	}
	received *= 5
	if err := s.Record(ctx, active, r); err != nil {
		t.Fatal(err)
	}
	view, err := s.read(ctx, window{kind: "node", sort: "total_asc", start: slot - 60, end: slot}, now)
	if err != nil || len(view.Items) != 2 {
		t.Fatalf("wrong report: %+v, %v", view, err)
	}
	first, next := view.Items[0], view.Items[1]
	if first.ID != string(active) || first.Interface != "eth0" || first.ReceivedBytes != "17179869221" ||
		first.TransmittedBytes != "8589934683" || first.TotalBytes != "25769803904" || first.SampleCount != 1 || first.Coverage != "partial" {
		t.Fatalf("duplicate or lost traffic: %+v", first)
	}
	if next.ID != string(unsampled) || next.Interface != "" || next.Coverage != "none" || next.SampleCount != 0 {
		t.Fatalf("unsampled node should not appear to have zero usage: %+v", next)
	}
	for _, kind := range []string{"subscription", "route"} {
		view, err := s.read(ctx, window{kind: kind, sort: "total_desc", start: slot - 60, end: slot}, now)
		if err != nil || len(view.Items) != 0 {
			t.Fatalf("empty %s history should be readable: %+v, %v", kind, view, err)
		}
	}
}

func TestTrafficMissingPeerPreventsCompleteCoverage(t *testing.T) {
	items := summarize(window{kind: "subscription", start: 10, end: 70},
		[]dbgen.B16TrafficSubjectsRow{{ID: "sub", Name: "Subscription", Active: 1}},
		[]dbgen.B16TrafficWindowRow{{SubjectID: "sub", NodeID: "node1", ObservedSlots: 60, CompleteSlots: 60}},
		[]dbgen.B16TrafficExpectedPeersRow{{SubjectID: "sub", NodeID: "node1"}, {SubjectID: "sub", NodeID: "node2"}})
	if len(items) != 1 || items[0].Coverage != "partial" || items[0].SampleCount != 60 {
		t.Fatalf("missing peer was not reflected: %+v", items)
	}
}
