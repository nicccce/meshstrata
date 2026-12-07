package controller

import (
	"context"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"

	protocol "github.com/nicccce/meshstrata/internal/control"
	"github.com/nicccce/meshstrata/internal/domain"
	"github.com/nicccce/meshstrata/internal/logging"
)

type logSourceStub struct {
	reads  int
	node   domain.ID
	limits protocol.LogLimits
}

func (s *logSourceStub) ReadLogTail(_ context.Context, node domain.ID, limits protocol.LogLimits) (logging.TailResult, error) {
	s.reads++
	s.node = node
	s.limits = limits
	return logging.TailResult{Records: []logging.TailRecord{}}, nil
}
func TestLogTailOnlyExplicitGuardedBoundedRequest(t *testing.T) {
	node := domain.ID("node_" + strings.Repeat("a", 32))
	source := new(logSourceStub)
	mux := http.NewServeMux()
	logTailRoute(mux, resourceGuard{}, source, func(context.Context, domain.ID) (domain.Node, error) { return domain.Node{}, nil })
	path := "/api/v1/nodes/" + string(node) + "/logs/tail"
	valid := `{"max_lines":30,"max_bytes":4096}`
	for _, tc := range []struct {
		method, query, body string
		auth, csrf          bool
		want                int
	}{
		{"GET", "", "", true, true, 405}, {"POST", "", valid, false, false, 401}, {"POST", "", valid, true, false, 403},
		{"POST", "?path=custom", valid, true, true, 400}, {"POST", "", `{"max_lines":1,"max_bytes":256,"path":"custom"}`, true, true, 400},
		{"POST", "", `{"max_lines":1,"max_lines":2,"max_bytes":256}`, true, true, 400}, {"POST", "", `{"max_lines":201,"max_bytes":256}`, true, true, 400},
		{"POST", "", `{"max_lines":1,"max_bytes":65537}`, true, true, 400}, {"POST", "", `{"max_lines":1}`, true, true, 400}, {"POST", "", valid, true, true, 200},
	} {
		r := httptest.NewRequest(tc.method, path+tc.query, strings.NewReader(tc.body))
		r.Header.Set("Content-Type", "application/json")
		if tc.auth {
			r.Header.Set("X-Test-Session", "admin")
		}
		if tc.csrf {
			r.Header.Set("Origin", "https://approved")
			r.Header.Set("X-CSRF-Token", "valid")
		}
		w := httptest.NewRecorder()
		mux.ServeHTTP(w, r)
		if w.Code != tc.want {
			t.Fatalf("%s %s: %d %s", tc.method, tc.body, w.Code, w.Body.String())
		}
		if tc.want == 200 && (!strings.Contains(w.Body.String(), `"records":[]`) || w.Header().Get("Cache-Control") != "no-store") {
			t.Fatal(w.Result())
		}
	}
	if source.reads != 1 || source.node != node || source.limits != (protocol.LogLimits{MaxLines: 30, MaxBytes: 4096}) {
		t.Fatal(source)
	}
}
