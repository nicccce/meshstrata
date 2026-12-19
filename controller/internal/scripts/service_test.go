package scripts

import (
	"context"
	"database/sql"
	"encoding/json"
	"errors"
	"io"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"

	"github.com/nicccce/meshstrata/controller/internal/secrets"
	"github.com/nicccce/meshstrata/controller/internal/storage"
	"github.com/nicccce/meshstrata/controller/internal/storage/dbgen"
)

const jobID = "script_12345678901234567890123456789012"
const nodeID = "node_12345678901234567890123456789012"

func fixture(t *testing.T) (*Service, input) {
	t.Helper()
	db, err := storage.Open(t.Context(), t.TempDir())
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { db.Close() })
	cipher, err := secrets.New(secrets.Options{CurrentKeyID: "k", Keys: map[string][]byte{"k": make([]byte, 32)}})
	if err != nil {
		t.Fatal(err)
	}
	return New(db, cipher, "docker", false), input{fields: fields{Name: "Quota", Language: "python", Interval: 5, Timeout: 15}, Source: "print(1)", Secret: new("only-for-this-job")}
}
func TestScriptWorker(t *testing.T) {
	s, in := fixture(t)
	ctx := t.Context()
	in.Enabled = true
	if err := s.save(ctx, jobID, in); err != nil {
		t.Fatal(err)
	}
	d, err := s.get(ctx, jobID)
	if err != nil || !d.HasSecret || d.Source != in.Source || d.Next <= time.Now().UnixMilli() {
		t.Fatal(d, err)
	}
	if _, err = s.claim(ctx, time.UnixMilli(d.Next-1)); !errors.Is(err, sql.ErrNoRows) {
		t.Fatal(err)
	}
	at := time.UnixMilli(d.Next)
	task, err := s.claim(ctx, at)
	if err != nil {
		t.Fatal(err)
	}
	if _, err = s.claim(ctx, at); !errors.Is(err, sql.ErrNoRows) {
		t.Fatal("overlap", err)
	}
	if err = s.action(ctx, jobID, "run", command{1, new("")}); err == nil {
		t.Fatal("manual overlap")
	}
	in.Expected = 1
	if err = s.save(ctx, jobID, in); err == nil {
		t.Fatal("modified active job")
	}
	s.execute = func(ctx context.Context, r request) result {
		if r.Trigger != "scheduled" || r.Secret != *in.Secret || r.Source != in.Source {
			t.Fatal("wrong material")
		}
		return result{state: "success", code: new(int64(0)), stdout: `{"pause_schedule":true,"status":"ok"}`, stderr: r.Secret}
	}
	if err = s.finish(task, s.invoke(task), at); err != nil {
		t.Fatal(err)
	}
	d, err = s.get(ctx, jobID)
	if err != nil || d.Enabled || d.Revision != 2 || len(d.Runs) != 1 || d.Runs[0].Stderr != "[REDACTED]" || d.LastStatus != "ok" {
		t.Fatal(d, err)
	}
	if items, e := s.list(ctx); e != nil || len(items) != 1 || items[0].LastStatus != "ok" {
		t.Fatal("missing report status", items, e)
	}
	if err = s.action(ctx, jobID, "run", command{2, new("")}); err == nil {
		t.Fatal("stale manual request")
	}
	in.Expected = 2
	in.Secret = nil
	if err = s.save(ctx, jobID, in); err != nil {
		t.Fatal(err)
	}
	if err = s.action(ctx, jobID, "run", command{3, &d.Runs[0].ID}); err != nil {
		t.Fatal(err)
	}
	if err = s.Recover(ctx); err != nil {
		t.Fatal(err)
	}
	d, err = s.get(ctx, jobID)
	if err != nil || d.Enabled || !d.HasSecret || d.Runs[0].State != "interrupted" {
		t.Fatal(d, err)
	}
	if _, err = s.claim(ctx, at.Add(time.Hour)); !errors.Is(err, sql.ErrNoRows) {
		t.Fatal("unexpected replay")
	}
}

func TestScriptQuota(t *testing.T) {
	s, in := fixture(t)
	ctx := t.Context()
	if err := s.db.Write(ctx, func(q *dbgen.Queries) error {
		if err := q.CreateNode(ctx, dbgen.CreateNodeParams{ID: nodeID, Name: "test", Role: "node", ControlAddress: "localhost", ConnectionMode: "direct", UpdatedAt: "now"}); err != nil {
			return err
		}
		return q.SaveTrafficQuota(ctx, dbgen.SaveTrafficQuotaParams{NodeID: nodeID, Revision: 2, InterfaceName: "eth0", Direction: "tx", LimitBytes: 1000, WarnPercent: 80, ResetDay: 1})
	}); err != nil {
		t.Fatal(err)
	}
	in.SyncQuota, in.NodeID = true, nodeID
	if err := s.save(ctx, jobID, in); err != nil {
		t.Fatal(err)
	}
	at := time.Date(2027, 1, 16, 12, 0, 0, 0, time.UTC)
	prev := ""
	for i, r := range []result{
		{state: "success", stdout: `{"used_bytes":"750"}`},
		{state: "failed", stdout: `{"used_bytes":"770"}`},
		{state: "success", stdout: `{"used_bytes":790}`, truncated: true},
		{state: "success", stdout: `{"used_bytes":"800","status":"error"}`},
		{state: "success", stdout: `{"used_bytes":"999","used_bytes":0}`},
		{state: "success", stdout: `{"used_bytes":850}`},
		{state: "success", stdout: `{"USED_BYTES":860}`},
		{state: "success", stdout: `{"used_bytes":870,"status":false}`},
	} {
		if err := s.action(ctx, jobID, "run", command{1, &prev}); err != nil {
			t.Fatal(err)
		}
		task, err := s.claim(ctx, at)
		if err != nil || !strings.Contains(task.meter.Snapshot, "eth0") {
			t.Fatal(err)
		}
		prev = task.run.ID
		done := at
		if i == 5 {
			done = at.AddDate(0, 1, 0)
		}
		if err = s.finish(task, r, done); err != nil {
			t.Fatal(err)
		}
		d, err := s.get(ctx, jobID)
		if err != nil || d.Runs[0].Synced != (i == 0) {
			t.Fatal(d, err)
		}
	}
	if err := s.db.Read(ctx, func(q *dbgen.Queries) error {
		m, err := q.GetTrafficQuota(ctx, nodeID)
		if err != nil || m.Revision != 3 || m.BaselineBytes != 750 {
			t.Fatal("bad calibration", m, err)
		}
		return nil
	}); err != nil {
		t.Fatal(err)
	}
}

func TestScriptTimeoutCancelAndRetention(t *testing.T) {
	s, in := fixture(t)
	ctx := t.Context()
	in.Enabled = true
	if err := s.save(ctx, jobID, in); err != nil {
		t.Fatal(err)
	}
	d, err := s.get(ctx, jobID)
	if err != nil {
		t.Fatal(err)
	}
	prev := ""
	for i := range 22 {
		if err = s.action(ctx, jobID, "run", command{d.Revision, &prev}); err != nil {
			t.Fatal(err)
		}
		task, e := s.claim(ctx, time.Now())
		if e != nil {
			t.Fatal(e)
		}
		prev = task.run.ID
		state := "timeout"
		if i == 1 {
			if err = s.action(ctx, jobID, "cancel", command{d.Revision + 1, &prev}); err == nil || task.ctx.Err() != nil {
				t.Fatal("stale revision cancelled a job")
			}
			if err = s.action(ctx, jobID, "cancel", command{d.Revision, &prev}); err != nil {
				t.Fatal(err)
			}
			if task.ctx.Err() == nil {
				t.Fatal("not cancelled")
			}
			state = "cancelled"
		}
		if err = s.finish(task, result{state: "timeout"}, time.Now()); err != nil {
			t.Fatal(err)
		}
		d, err = s.get(ctx, jobID)
		if err != nil || d.Runs[0].State != state || d.Enabled || len(d.Runs) != min(i+1, 20) {
			t.Fatal(i, err)
		}
	}
	if err = s.action(ctx, jobID, "delete", command{d.Revision, &prev}); err != nil {
		t.Fatal(err)
	}
	if _, err = s.get(ctx, jobID); !errors.Is(err, sql.ErrNoRows) {
		t.Fatal(err)
	}
}

type guards struct{ reads, writes int }

func (g *guards) Read(h http.Handler) http.Handler  { g.reads++; return h }
func (g *guards) Write(h http.Handler) http.Handler { g.writes++; return h }

func TestScriptHTTP(t *testing.T) {
	s, in := fixture(t)
	mux := http.NewServeMux()
	g := &guards{}
	s.Register(mux, g)
	if g.reads != 2 || g.writes != 4 {
		t.Fatal("unguarded endpoint")
	}
	const base = "/api/v1/scripts"
	const path = base + "/" + jobID
	call := func(method, path, body string, status int) string {
		t.Helper()
		r := httptest.NewRequest(method, path, strings.NewReader(body))
		r.Header.Set("Content-Type", "application/json")
		w := httptest.NewRecorder()
		mux.ServeHTTP(w, r)
		if w.Code != status || strings.Contains(w.Body.String(), "only-for-this-job") || w.Header().Get("Cache-Control") != "no-store" {
			t.Fatal(w.Code, w.Body.String())
		}
		return w.Body.String()
	}
	b, _ := json.Marshal(in)
	s.runtime = ""
	call("PUT", path, string(b), 200)
	call("PUT", path, string(b), 409)
	if out := call("GET", base, "", 200); strings.Contains(out, in.Source) || !strings.Contains(out, `"enabled":false`) {
		t.Fatal(out)
	}
	call("GET", path+"?extra=true", "", 400)
	call("PUT", path, `{"expected_revision":1,"expected_revision":2}`, 400)
	cmd := `{"expected_revision":1,"last_run_id":""}`
	call("POST", path+"/run", cmd, 403)
	s.runtime = "docker"
	in.Network, in.Enabled, in.Expected = true, true, 1
	b, _ = json.Marshal(in)
	call("PUT", path, string(b), 403)
	call("POST", path+"/run", cmd, 200)
	call("POST", path+"/run", cmd, 409)
}

func TestIsolatedArgumentsAndOutputLimit(t *testing.T) {
	r := request{Source: "not-in-argv", Secret: "not-in-history", RunID: "run_123"}
	args := strings.Join(containerArgs(r), " ")
	if strings.Contains(args, r.Secret) || strings.Contains(args, r.Source) || !strings.Contains(args, "--network=none") || !strings.Contains(args, "--read-only") || strings.Contains(args, "--volume") {
		t.Fatal("unexpected flags")
	}
	w := &limitedOutput{limit: 8}
	if _, err := io.Copy(w, strings.NewReader(strings.Repeat("x", 9999))); err != nil || !w.truncated || w.buf.Len() != 8 {
		t.Fatal(err)
	}
	text, cut := cleanOutput("hello"+r.Secret, r.Secret, 8)
	if !cut || text != "hello[RE" {
		t.Fatal(text)
	}
}
