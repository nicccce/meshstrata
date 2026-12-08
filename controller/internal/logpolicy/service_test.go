package logpolicy

import (
	"context"
	"encoding/json"
	"github.com/nicccce/meshstrata/controller/internal/storage"
	"github.com/nicccce/meshstrata/internal/domain"
	"github.com/nicccce/meshstrata/internal/logging"
	"net/http"
	"net/http/httptest"
	"os"
	"strings"
	"testing"
	"time"
)

type guard struct{}

func (guard) Read(h http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Header.Get("Session") != "yes" {
			w.WriteHeader(401)
			return
		}
		h.ServeHTTP(w, r)
	})
}
func (g guard) Write(h http.Handler) http.Handler {
	return g.Read(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Header.Get("Origin") != "https://admin.test" || r.Header.Get("X-CSRF-Token") != "csrf" {
			w.WriteHeader(403)
			return
		}
		h.ServeHTTP(w, r)
	}))
}
func fixture(t *testing.T) *Service {
	t.Helper()
	dir := t.TempDir()
	os.Chmod(dir, 0700)
	db, e := storage.Open(context.Background(), dir)
	if e != nil {
		t.Fatal(e)
	}
	t.Cleanup(func() { db.Close() })
	w, e := logging.Open(dir, "controller", logging.DefaultPolicy())
	if e != nil {
		t.Fatal(e)
	}
	t.Cleanup(func() { w.Close() })
	m, e := logging.NewManager(w, "error")
	if e != nil {
		t.Fatal(e)
	}
	return New(db, db.InstanceID, m, nil, guard{}, func(context.Context, domain.ID) (domain.Node, error) { return domain.Node{}, nil })
}
func TestLogPolicyPriorityCASReplayAndDebug(t *testing.T) {
	s := fixture(t)
	ctx := context.Background()
	first, e := s.Get(ctx)
	if e != nil || first.Configured || first.Policy.Level != "warn" || first.Controller.Report.EffectiveLevel != "error" {
		t.Fatal(first, e)
	}
	in := SaveInput{Mutation: Mutation{first.Revision, "save"}, Policy: logging.Spec("info", logging.DefaultPolicy())}
	v, e := s.Save(ctx, in)
	if e != nil || !v.Configured || v.Controller.State != "confirmed" {
		t.Fatal(v, e)
	}
	if _, e = s.Save(ctx, SaveInput{Mutation: Mutation{first.Revision, "stale"}, Policy: in.Policy}); e == nil {
		t.Fatal("stale CAS accepted")
	}
	replay, e := s.Save(ctx, in)
	if e != nil || !replay.Replayed || replay.Revision != v.Revision {
		t.Fatal(replay, e)
	}
	changed := in
	changed.Policy.Level = "warn"
	if _, e = s.Save(ctx, changed); e == nil {
		t.Fatal("key conflict")
	}
	start := DebugInput{Mutation: Mutation{v.Revision, "start"}, DurationSeconds: 1}
	debug, e := s.StartDebug(ctx, start)
	if e != nil || debug.Controller.Report.EffectiveLevel != "debug" || debug.DebugUntil == nil {
		t.Fatal(debug, e)
	}
	same, e := s.StartDebug(ctx, start)
	if e != nil || !same.DebugUntil.Equal(*debug.DebugUntil) || !same.Replayed {
		t.Fatal("replay extended debug", same, e)
	}
	time.Sleep(1100 * time.Millisecond)
	expired, e := s.Get(ctx)
	if e != nil || expired.Controller.Report.EffectiveLevel != "info" || expired.DebugState != "expired" {
		t.Fatal(expired, e)
	}
	stopped, e := s.StopDebug(ctx, Mutation{debug.Revision, "stop"})
	if e != nil || stopped.DebugUntil != nil || stopped.Controller.Report.EffectiveLevel != "info" {
		t.Fatal(stopped, e)
	}
	if _, e = s.StartDebug(ctx, DebugInput{Mutation: Mutation{stopped.Revision, "infinite"}, DurationSeconds: 3601}); e == nil {
		t.Fatal("unbounded debug")
	}
}
func TestLogPolicyHTTPAuthStrictFields(t *testing.T) {
	s := fixture(t)
	h := s.Handler()
	body := `{"expected_revision":1,"idempotency_key":"save","policy":{"level":"warn","file_bytes":1024,"files":2,"total_bytes":2048,"retention_seconds":60}}`
	call := func(raw string, session, csrf bool) int {
		r := httptest.NewRequest("PUT", "/api/v1/settings/logs", strings.NewReader(raw))
		r.Header.Set("Content-Type", "application/json")
		if session {
			r.Header.Set("Session", "yes")
		}
		if csrf {
			r.Header.Set("Origin", "https://admin.test")
			r.Header.Set("X-CSRF-Token", "csrf")
		}
		w := httptest.NewRecorder()
		h.ServeHTTP(w, r)
		if w.Code == 200 {
			var v Settings
			if json.Unmarshal(w.Body.Bytes(), &v) != nil || v.Controller.State != "confirmed" {
				t.Fatal(w.Body.String())
			}
		}
		return w.Code
	}
	if call(body, false, false) != 401 || call(body, true, false) != 403 {
		t.Fatal("missing auth")
	}
	for _, raw := range []string{strings.Replace(body, `"level":"warn"`, `"level":"debug"`, 1), strings.Replace(body, `"files":2`, `"files":2,"files":3`, 1), strings.Replace(body, `"files":2`, `"files":null`, 1), strings.Replace(body, `"files":2`, `"files":2,"path":"/tmp/other"`, 1)} {
		if code := call(raw, true, true); code != 400 {
			t.Fatal(raw, code)
		}
	}
	if code := call(body, true, true); code != 200 {
		t.Fatal(code)
	}
}
