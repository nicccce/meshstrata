package traffic

import (
	"context"
	"fmt"
	"reflect"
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

func TestTrafficCalendarMonthUsesPinnedEnd(t *testing.T) {
	boundary := time.Date(2027, time.January, 1, 0, 0, 0, 0, monthZone)
	now := boundary.Add(25 * time.Minute)
	current, ok := parseWindow("period=month", now)
	if !ok || current.start != control.TrafficSlot(boundary) {
		t.Fatalf("wrong current month: %+v", current)
	}
	previousEnd := control.TrafficSlot(boundary.Add(-time.Minute))
	previous, ok := parseWindow(fmt.Sprintf("period=month&end_slot=%d&offset=50", previousEnd), now)
	if !ok || previous.end != previousEnd || previous.start != control.TrafficSlot(boundary.AddDate(0, -1, 0)) {
		t.Fatalf("pagination changed month: %+v", previous)
	}
	for _, query := range []string{"period=month&hours=24", "period=year", "period=lifetime&offset=50"} {
		if _, ok := parseWindow(query, now); ok {
			t.Errorf("accepted %q", query)
		}
	}
	if w, ok := parseWindow("period=month", boundary); !ok || w.start != w.end {
		t.Fatalf("first minute of a month must allow an empty window: %+v", w)
	}
}

func TestTrafficLongTotalsSurviveMinutePruning(t *testing.T) {
	ctx := context.Background()
	db, err := storage.Open(ctx, t.TempDir())
	if err != nil {
		t.Fatal(err)
	}
	defer db.Close()
	monthStart := time.Date(2026, time.December, 1, 0, 0, 0, 0, monthZone)
	now := monthStart.Add(3*24*time.Hour + time.Minute).UTC()
	monthSlot, latest := control.TrafficSlot(monthStart), control.TrafficSlot(now)
	const node = "node_00000000000000000000000000000001"
	if err := db.Write(ctx, func(q *dbgen.Queries) error {
		if err := q.CreateNode(ctx, dbgen.CreateNodeParams{ID: node, Name: "entry", ConnectionMode: "direct",
			Role: "node", ControlAddress: "127.0.0.1", UpdatedAt: stamp(now)}); err != nil {
			return err
		}
		for _, row := range []struct{ slot, received, transmitted, observed int64 }{
			{monthSlot, 11, 7, 1}, // Ends at midnight and belongs to November.
			{monthSlot + 1, 0, 0, 0},
			{monthSlot + 2, 1<<34 + 19, 2, 1},
			{monthSlot + 3, 35, 20, 1},
			{latest, 41, 3, 1},
		} {
			if _, err := q.B16InsertTrafficReport(ctx, dbgen.B16InsertTrafficReportParams{Slot: row.slot, NodeID: node}); err != nil {
				return err
			}
			if err := q.B16InsertTrafficSample(ctx, dbgen.B16InsertTrafficSampleParams{
				Slot: row.slot, NodeID: node, Kind: "node", SubjectID: node, InterfaceName: "eth0",
				Received: row.received, Transmitted: row.transmitted, Observed: row.observed, Expected: 1,
			}); err != nil {
				return err
			}
		}
		return nil
	}); err != nil {
		t.Fatal(err)
	}
	s := New(db)
	read := func(query string) history {
		t.Helper()
		w, ok := parseWindow(query, now)
		if !ok {
			t.Fatalf("invalid query %q", query)
		}
		view, err := s.read(ctx, w, now)
		if err != nil || len(view.Items) != 1 {
			t.Fatalf("%q: %+v, %v", query, view, err)
		}
		return view
	}
	month, lifetime, day := read("period=month"), read("period=lifetime"), read("hours=24")
	if row := month.Items[0]; row.ReceivedBytes != "17179869279" || row.TransmittedBytes != "25" || row.SampleCount != 3 ||
		row.RecordedSince == nil || !row.RecordedSince.Equal(monthStart.Add(time.Minute)) || !month.StartedAt.Equal(monthStart) {
		t.Fatalf("wrong monthly usage: %+v", month)
	}
	if row := lifetime.Items[0]; row.ReceivedBytes != "17179869290" || row.TransmittedBytes != "32" || row.SampleCount != 4 ||
		row.Coverage != "partial" || !lifetime.StartedAt.Equal(monthStart.Add(-time.Minute)) {
		t.Fatalf("wrong cumulative usage: %+v", lifetime)
	}
	if row := day.Items[0]; row.TotalBytes != "44" || row.RecordedSince != nil {
		t.Fatalf("wrong 24-hour usage: %+v", day)
	}
	for range 2 {
		if err := db.Write(ctx, func(q *dbgen.Queries) error { return q.B16PruneTrafficReports(ctx, latest-retentionMinutes) }); err != nil {
			t.Fatal(err)
		}
		if !reflect.DeepEqual(month, read("period=month")) || !reflect.DeepEqual(lifetime, read("period=lifetime")) || !reflect.DeepEqual(day, read("hours=24")) {
			t.Fatal("pruning changed or double-counted usage")
		}
	}
}
