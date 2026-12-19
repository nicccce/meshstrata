package traffic

import (
	"database/sql"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"reflect"
	"strings"
	"testing"
	"time"

	"github.com/nicccce/meshstrata/controller/internal/storage"
	"github.com/nicccce/meshstrata/controller/internal/storage/dbgen"
	"github.com/nicccce/meshstrata/internal/control"
	"github.com/nicccce/meshstrata/internal/domain"
)

const testNode = "node_00000000000000000000000000000001"

func quotaFixture(t *testing.T) *Service {
	t.Helper()
	ctx := t.Context()
	db, err := storage.Open(ctx, t.TempDir())
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { db.Close() })
	if err = db.Write(ctx, func(q *dbgen.Queries) error {
		return q.CreateNode(ctx, dbgen.CreateNodeParams{ID: testNode, Name: "server", ConnectionMode: "direct", Role: "node", ControlAddress: "localhost", UpdatedAt: stamp(time.Now().UTC())})
	}); err != nil {
		t.Fatal(err)
	}
	return New(db)
}

func quotaSample(t *testing.T, s *Service, at time.Time, rx, tx int64) {
	t.Helper()
	ctx, slot := t.Context(), control.TrafficSlot(at)
	if err := s.db.Write(ctx, func(q *dbgen.Queries) error {
		if _, err := q.B16InsertTrafficReport(ctx, dbgen.B16InsertTrafficReportParams{NodeID: testNode, Slot: slot}); err != nil {
			return err
		}
		for _, name := range []string{"eth0", "tun0"} {
			if err := q.B16InsertTrafficSample(ctx, dbgen.B16InsertTrafficSampleParams{Slot: slot, NodeID: testNode, SubjectID: testNode, Kind: "node", InterfaceName: name, Received: rx, Transmitted: tx, Observed: 1, Expected: 1}); err != nil {
				return err
			}
		}
		return nil
	}); err != nil {
		t.Fatal(err)
	}
}

func policyInput() quotaInput {
	return quotaInput{
		Mutation: domain.Mutation{ExpectedRevision: 1, IdempotencyKey: "first"},
		Policy:   &quotaPolicy{Interface: "eth0", Direction: "tx", LimitBytes: "1000", WarnPercent: 80, ResetDay: 15, UTCOffset: new(int64(-5))},
	}
}

func TestBillingCycle(t *testing.T) {
	for _, tc := range []struct {
		at, start, end string
		day, zone      int64
	}{
		{"2028-02-28T15:59:00Z", "2028-01-30T16:00:00Z", "2028-02-28T16:00:00Z", 31, 8},
		{"2028-02-28T16:00:00Z", "2028-02-28T16:00:00Z", "2028-03-30T16:00:00Z", 31, 8},
		{"2027-01-01T04:59:00Z", "2026-12-01T05:00:00Z", "2027-01-01T05:00:00Z", 1, -5},
	} {
		now, _ := time.Parse(time.RFC3339, tc.at)
		start, end := billingCycle(now, tc.day, tc.zone)
		if start.Format(time.RFC3339) != tc.start || end.Format(time.RFC3339) != tc.end {
			t.Errorf("%v: got %v to %v", tc, start, end)
		}
	}
}

func TestQuotaArchivedUsageAndCalibration(t *testing.T) {
	s, ctx := quotaFixture(t), t.Context()
	start := time.Date(2027, 1, 15, 5, 0, 0, 0, time.UTC)
	at := start.Add(17 * time.Minute)
	later := at.Add(3 * 24 * time.Hour)
	input := policyInput()
	if v, err := s.updateQuota(ctx, testNode, input, at); err != nil || v.Usage.Status != "unknown" || v.Usage.UsedBytes != nil || v.Usage.RemainingBytes != nil {
		t.Fatalf("missing samples: %+v %v", v, err)
	}
	quotaSample(t, s, start, 10, 9999) // ends at reset
	quotaSample(t, s, at, 1<<40, 800)
	if v, err := s.updateQuota(ctx, testNode, input, at); err != nil || v.Revision != 2 || v.Usage.Status != "warning" || *v.Usage.RemainingBytes != "200" || v.Usage.SampleCount != 1 || v.Usage.ExpectedSamples != 17 {
		t.Fatalf("replay: %+v %v", v, err)
	}
	input.ExpectedRevision = 2
	input.IdempotencyKey = "calibrate"
	input.SetUsedBytes = new("750")
	if v, err := s.updateQuota(ctx, testNode, input, at); err != nil || *v.Usage.UsedBytes != "750" || v.Usage.ExpectedSamples != 0 {
		t.Fatalf("calibration: %+v %v", v, err)
	}
	quotaSample(t, s, at.Add(time.Minute), 1<<40, 50)
	quotaSample(t, s, at.Add(2*time.Minute), 100, 100)
	quotaSample(t, s, later, 8, 100)
	check := func() *quotaUsage {
		t.Helper()
		v, err := s.updateQuota(ctx, testNode, input, later)
		if err != nil || v.Revision != 3 || v.Usage.Status != "exhausted" || *v.Usage.UsedBytes != "1000" || *v.Usage.RemainingBytes != "0" || v.Usage.SampleCount != 3 || !v.Usage.BaselineAt.Equal(at) || !v.Usage.LastObservedAt.Equal(later) {
			t.Fatalf("usage: %+v %v", v.Usage, err)
		}
		return v.Usage
	}
	before := check()
	if err := s.db.Write(ctx, func(q *dbgen.Queries) error {
		return q.B16PruneTrafficReports(ctx, control.TrafficSlot(later)-retentionMinutes)
	}); err != nil {
		t.Fatal(err)
	}
	if !reflect.DeepEqual(before, check()) {
		t.Fatal("hourly archival changed usage")
	}
	input = policyInput()
	input.ExpectedRevision = 3
	input.IdempotencyKey = "larger"
	input.Policy.LimitBytes = "2000"
	v, err := s.updateQuota(ctx, testNode, input, later)
	if err != nil || v.Usage.Status != "normal" || *v.Usage.UsedBytes != "1000" {
		t.Fatal("limit change lost calibration", err)
	}
	v, err = s.updateQuota(ctx, testNode, input, v.Usage.ResetsAt)
	if err != nil || v.Usage.BaselineAt != nil || v.Usage.Status != "unknown" || v.Usage.ExpectedSamples != 0 {
		t.Fatal("calibration leaked into next month", err)
	}
	input.Policy.Direction = "rx"
	input.IdempotencyKey = "rx"
	input.ExpectedRevision = 4
	v, err = s.updateQuota(ctx, testNode, input, later)
	if err != nil || v.Usage.BaselineAt != nil || *v.Usage.UsedBytes != "2199023255660" || v.Usage.SampleCount != 4 {
		t.Fatalf("hourly receive: %+v %v", v.Usage, err)
	}
	input.Policy.Direction = "both"
	input.Policy.UTCOffset = new(int64(8))
	input.Policy.ResetDay = 1
	input.ExpectedRevision = 5
	input.IdempotencyKey = "calendar"
	v, err = s.updateQuota(ctx, testNode, input, later)
	if err != nil || *v.Usage.UsedBytes != "2199023266719" || v.Usage.SampleCount != 5 {
		t.Fatalf("calendar month double counted: %+v %v", v.Usage, err)
	}
}

func TestQuotaHTTP(t *testing.T) {
	s := quotaFixture(t)
	mux := http.NewServeMux()
	mux.HandleFunc("GET /api/v1/traffic/quotas", s.Quotas)
	mux.HandleFunc("PUT /api/v1/nodes/{node_id}/traffic-quota", s.PutQuota)
	get := "/api/v1/traffic/quotas?node_id=" + testNode
	put := "/api/v1/nodes/" + testNode + "/traffic-quota"
	request := func(method, path, body string, want int) string {
		t.Helper()
		r := httptest.NewRequest(method, path, strings.NewReader(body))
		r.Header.Set("Content-Type", "application/json")
		w := httptest.NewRecorder()
		mux.ServeHTTP(w, r)
		if w.Code != want || w.Header().Get("Cache-Control") != "no-store" {
			t.Fatalf("%s %s: %d %s", method, path, w.Code, w.Body.String())
		}
		return w.Body.String()
	}
	if !strings.Contains(request("GET", get, "", 200), `"policy":null`) {
		t.Fatal("enabled by default")
	}
	request("GET", get+"&node_id="+testNode, "", 400)
	request("GET", get+"&extra=1", "", 400)
	request("GET", get+"1", "", 400)
	request("GET", strings.Replace(get, "01", "02", 1), "", 404)
	input := policyInput()
	raw, _ := json.Marshal(input)
	for _, body := range []string{
		"{}", string(raw) + "{}", `{"disable":true,` + string(raw[1:]), `{"foo":1,` + string(raw[1:]), `{"expected_revision":1,` + string(raw[1:]),
		strings.Replace(string(raw), `,"utc_offset":-5`, "", 1),
		strings.Replace(string(raw), "eth0", "../", 1), strings.Replace(string(raw), "1000", "0", 1), strings.Replace(string(raw), "1000", "9223372036854775808", 1),
		strings.Replace(string(raw), "tx", "all", 1), strings.Replace(string(raw), "80", "100", 1), strings.Replace(string(raw), "15", "32", 1), strings.Replace(string(raw), "-5", "-13", 1),
	} {
		request("PUT", put, body, 400)
	}
	request("PUT", put, string(raw), 200)
	request("PUT", put, strings.Replace(string(raw), "tx", "rx", 1), 409)
	request("PUT", put, strings.Replace(string(raw), "first", "stale", 1), 409)
	if !strings.Contains(request("GET", get, "", 200), `"direction":"tx"`) {
		t.Fatal("missing saved policy")
	}
	request("PUT", put, `{"expected_revision":2,"idempotency_key":"off","disable":true}`, 200)
	if !strings.Contains(request("GET", get, "", 200), `"policy":null`) {
		t.Fatal("disable failed")
	}
	ctx := t.Context()
	if err := s.db.Write(ctx, func(q *dbgen.Queries) error {
		// Edits to a monitor must not advance the runtime revision.
		when := stamp(time.Now().UTC())
		changed, err := q.B02RemoveNode(ctx, dbgen.B02RemoveNodeParams{
			ID: testNode, Revision: 1, UpdatedAt: when, RemovedAt: sql.NullString{String: when, Valid: true},
		})
		if err == nil && changed != 1 {
			t.Error("monitor edit changed the runtime revision")
		}
		return err
	}); err != nil {
		t.Fatal(err)
	}
	request("GET", get, "", 404)
	request("PUT", put, string(raw), 404)
}

func TestQuotaLargeReadings(t *testing.T) {
	s, ctx := quotaFixture(t), t.Context()
	at := time.Date(2027, 1, 16, 1, 0, 0, 0, time.UTC)
	input := policyInput()
	input.Policy.LimitBytes = "9223372036854775807"
	input.SetUsedBytes = new("9223372036854775806")
	v, err := s.updateQuota(ctx, testNode, input, at)
	if err != nil || v.Usage.Status != "warning" || *v.Usage.RemainingBytes != "1" {
		t.Fatalf("lost precision at the warning threshold: %+v %v", v.Usage, err)
	}
	next := at.Add(time.Minute)
	quotaSample(t, s, next, 0, 42)
	v, err = s.updateQuota(ctx, testNode, input, next)
	if err != nil || v.Usage.Status != "exhausted" || *v.Usage.UsedBytes != "9223372036854775848" || *v.Usage.RemainingBytes != "0" {
		t.Fatalf("overflow in usage: %+v %v", v.Usage, err)
	}
}
