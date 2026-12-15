package traffic

import (
	"cmp"
	"context"
	"math/big"
	"net/http"
	"net/url"
	"slices"
	"strconv"
	"time"

	"github.com/nicccce/meshstrata/controller/internal/storage/dbgen"
	"github.com/nicccce/meshstrata/internal/control"
	"github.com/nicccce/meshstrata/internal/httpx"
)

const pageSize = 50

type window struct {
	kind, sort string
	start, end int64
	offset     int
}

type history struct {
	Kind       string    `json:"kind"`
	StartedAt  time.Time `json:"started_at"`
	EndedAt    time.Time `json:"ended_at"`
	EndSlot    int64     `json:"end_slot"`
	Items      []summary `json:"items"`
	NextOffset *int      `json:"next_offset"`
}

type summary struct {
	ID               string `json:"id"`
	Name             string `json:"name"`
	Interface        string `json:"interface,omitempty"`
	ReceivedBytes    string `json:"received_bytes"`
	TransmittedBytes string `json:"transmitted_bytes"`
	TotalBytes       string `json:"total_bytes"`
	SampleCount      int64  `json:"sample_count"`
	Coverage         string `json:"coverage"`
}

type total struct {
	summary
	received, transmitted, combined big.Int
	completeSlots                   map[string]int64
}

func parseWindow(raw string, now time.Time) (window, bool) {
	w := window{kind: "node", sort: "total_desc", end: control.TrafficSlot(now)}
	q, err := url.ParseQuery(raw)
	if err != nil {
		return w, false
	}
	minutes := int64(24 * 60)
	for key, vals := range q {
		if len(vals) != 1 || vals[0] == "" {
			return w, false
		}
		switch key {
		case "kind":
			w.kind = vals[0]
		case "sort":
			w.sort = vals[0]
		case "hours":
			switch vals[0] {
			case "1":
				minutes = 60
			case "24":
			default:
				return w, false
			}
		case "end_slot":
			w.end, err = strconv.ParseInt(vals[0], 10, 64)
		case "offset":
			var n int64
			n, err = strconv.ParseInt(vals[0], 10, 32)
			w.offset = int(n)
		default:
			return w, false
		}
		if err != nil {
			return w, false
		}
	}
	latest := control.TrafficSlot(now)
	if w.end < latest-retentionMinutes+minutes || w.end > latest || w.offset < 0 || w.offset > 0 && !q.Has("end_slot") ||
		w.kind != "node" && w.kind != "subscription" && w.kind != "route" || w.sort != "total_desc" && w.sort != "total_asc" {
		return w, false
	}
	w.start = w.end - minutes
	return w, true
}

func addBytes(dst *big.Int, high, low int64) {
	var bytes big.Int
	bytes.SetInt64(high).Lsh(&bytes, 32)
	dst.Add(dst, &bytes)
	dst.Add(dst, bytes.SetInt64(low))
}

func summarize(w window, names []dbgen.B16TrafficSubjectsRow, rows []dbgen.B16TrafficWindowRow, peers []dbgen.B16TrafficExpectedPeersRow) []total {
	totals := make(map[seriesKey]*total)
	known := make(map[string]dbgen.B16TrafficSubjectsRow, len(names))
	found := make(map[string]bool, len(names))
	expected := make(map[string][]string)
	for _, p := range peers {
		expected[p.SubjectID] = append(expected[p.SubjectID], p.NodeID)
	}
	for _, n := range names {
		known[n.ID] = n
	}
	for _, row := range rows {
		n, ok := known[row.SubjectID]
		if !ok {
			continue
		}
		key := seriesKey{id: row.SubjectID, interfaceName: row.InterfaceName}
		t := totals[key]
		if t == nil {
			t = &total{summary: summary{ID: n.ID, Name: n.Name, Interface: row.InterfaceName}, completeSlots: make(map[string]int64)}
			totals[key] = t
		}
		found[n.ID] = true
		t.SampleCount += row.ObservedSlots
		t.completeSlots[row.NodeID] = row.CompleteSlots
		addBytes(&t.received, row.ReceivedHigh, row.ReceivedLow)
		addBytes(&t.transmitted, row.TransmittedHigh, row.TransmittedLow)
	}
	for _, n := range names {
		if n.Active != 0 && !found[n.ID] {
			totals[seriesKey{id: n.ID}] = &total{summary: summary{ID: n.ID, Name: n.Name}}
		}
	}
	items := make([]total, 0, len(totals))
	for _, t := range totals {
		t.Coverage = "none"
		if t.SampleCount > 0 {
			t.Coverage = "complete"
			for _, n := range expected[t.ID] {
				if t.completeSlots[n] != w.end-w.start {
					t.Coverage = "partial"
				}
			}
			for _, slots := range t.completeSlots {
				if slots != w.end-w.start {
					t.Coverage = "partial"
				}
			}
		}
		t.combined.Add(&t.received, &t.transmitted)
		t.ReceivedBytes, t.TransmittedBytes, t.TotalBytes = t.received.String(), t.transmitted.String(), t.combined.String()
		items = append(items, *t)
	}
	slices.SortFunc(items, func(a, b total) int {
		if a.SampleCount == 0 && b.SampleCount != 0 {
			return 1
		}
		if a.SampleCount != 0 && b.SampleCount == 0 {
			return -1
		}
		if order := a.combined.Cmp(&b.combined); order != 0 {
			if w.sort == "total_desc" {
				return -order
			}
			return order
		}
		return cmp.Or(cmp.Compare(a.ID, b.ID), cmp.Compare(a.Interface, b.Interface))
	})
	return items
}

func (s *Service) read(ctx context.Context, w window, now time.Time) (history, error) {
	out := history{Kind: w.kind, StartedAt: time.Unix(60*w.start, 0).UTC(), EndedAt: time.Unix(60*w.end, 0).UTC(),
		EndSlot: w.end, Items: []summary{}}
	var names []dbgen.B16TrafficSubjectsRow
	var rows []dbgen.B16TrafficWindowRow
	var peers []dbgen.B16TrafficExpectedPeersRow
	err := s.db.Read(ctx, func(q *dbgen.Queries) error {
		var err error
		names, err = q.B16TrafficSubjects(ctx, w.kind)
		if err != nil {
			return err
		}
		rows, err = q.B16TrafficWindow(ctx, dbgen.B16TrafficWindowParams{Kind: w.kind, StartSlot: w.start, EndSlot: w.end})
		if err != nil || w.kind == "node" {
			return err
		}
		peers, err = q.B16TrafficExpectedPeers(ctx, dbgen.B16TrafficExpectedPeersParams{Kind: w.kind, Now: stamp(now)})
		return err
	})
	if err != nil {
		return out, err
	}
	items := summarize(w, names, rows, peers)
	if w.offset < len(items) {
		end := min(w.offset+pageSize, len(items))
		for _, item := range items[w.offset:end] {
			out.Items = append(out.Items, item.summary)
		}
		if end < len(items) {
			out.NextOffset = &end
		}
	}
	return out, nil
}

func (s *Service) History(w http.ResponseWriter, r *http.Request) {
	now := time.Now().UTC()
	w.Header().Set("Cache-Control", "no-store")
	params, ok := parseWindow(r.URL.RawQuery, now)
	if !ok {
		httpx.Error(w, http.StatusBadRequest, "INVALID_ARGUMENT")
		return
	}
	out, err := s.read(r.Context(), params, now)
	if err != nil {
		httpx.Error(w, http.StatusServiceUnavailable, "USAGE_UNAVAILABLE")
		return
	}
	httpx.JSON(w, http.StatusOK, out)
}
