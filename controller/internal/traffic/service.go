package traffic

import (
	"context"
	"time"

	"github.com/nicccce/meshstrata/controller/internal/storage"
	"github.com/nicccce/meshstrata/controller/internal/storage/dbgen"
	"github.com/nicccce/meshstrata/internal/control"
	"github.com/nicccce/meshstrata/internal/domain"
)

// Retain enough complete minutes to read a 24-hour window and page through it.
const retentionMinutes = 48 * 60

type Service struct{ db storage.Database }

func New(db storage.Database) *Service { return &Service{db: db} }

type seriesKey struct {
	kind, id, interfaceName string
}

type sample struct {
	received, transmitted int64
	observed, expected    int64
}

func observedSample(received, transmitted *uint64) sample {
	out := sample{expected: 1}
	if received != nil && transmitted != nil {
		out.received, out.transmitted, out.observed = int64(*received), int64(*transmitted), 1
	}
	return out
}

func addSample(values map[seriesKey]sample, key seriesKey, delta sample) {
	v := values[key]
	v.received += delta.received
	v.transmitted += delta.transmitted
	v.observed += delta.observed
	v.expected += delta.expected
	values[key] = v
}

// Record writes the report receipt and its authorized aggregates atomically.
// A repeated slot is an acknowledgment of the original write.
func (s *Service) Record(ctx context.Context, node domain.ID, r control.TrafficReport) error {
	now := time.Now().UTC()
	return s.db.Write(ctx, func(q *dbgen.Queries) error {
		id := string(node)
		row, err := q.GetNode(ctx, id)
		if err != nil {
			return err
		}
		if row.RemovedAt.Valid {
			return &domain.Problem{Code: domain.NotFound}
		}
		added, err := q.B16InsertTrafficReport(ctx, dbgen.B16InsertTrafficReportParams{Slot: r.Slot, NodeID: id})
		if err != nil || added == 0 {
			return err
		}
		values := make(map[seriesKey]sample, len(r.Interfaces)+2*len(r.Entries))
		for _, item := range r.Interfaces {
			values[seriesKey{kind: "node", id: id, interfaceName: item.Name}] = observedSample(item.ReceivedBytes, item.TransmittedBytes)
		}
		entries := make(map[control.UsageIdentity]control.TrafficEntry, len(r.Entries))
		for _, item := range r.Entries {
			entries[item.UsageIdentity] = item
		}
		scope, err := q.B16TrafficEntryScope(ctx, dbgen.B16TrafficEntryScopeParams{NodeID: id, Now: stamp(now)})
		if err != nil {
			return err
		}
		startedAt := stamp(time.Unix((r.Slot-1)*60, 0).UTC())
		for _, item := range scope {
			key := control.UsageIdentity{EntryID: domain.ID(item.EntryKey), IdentityID: domain.ID(item.IdentityKey), Generation: domain.Revision(item.Generation)}
			entry := entries[key]
			if item.AdoptedAt.Valid && item.AdoptedAt.String > startedAt {
				// This sample spans an entrance switch. A minute total cannot
				// distinguish which bytes were authorized before cutover.
				entry = control.TrafficEntry{}
			}
			delta := observedSample(entry.DownloadedBytes, entry.UploadedBytes)
			addSample(values, seriesKey{kind: "subscription", id: item.SubscriptionID}, delta)
			addSample(values, seriesKey{kind: "route", id: item.RouteID}, delta)
		}
		for key, v := range values {
			if err := q.B16InsertTrafficSample(ctx, dbgen.B16InsertTrafficSampleParams{
				Slot: r.Slot, NodeID: id, Kind: key.kind, SubjectID: key.id, InterfaceName: key.interfaceName,
				Received: v.received, Transmitted: v.transmitted, Observed: v.observed, Expected: v.expected,
			}); err != nil {
				return err
			}
		}
		return q.B16PruneTrafficReports(ctx, control.TrafficSlot(now)-retentionMinutes)
	})
}

func stamp(at time.Time) string { return at.Format("2006-01-02T15:04:05.000000000Z") }
