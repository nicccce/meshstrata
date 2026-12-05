package controller

import (
	"context"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"

	channel "github.com/nicccce/meshstrata/controller/internal/control"
	"github.com/nicccce/meshstrata/internal/domain"
)

type resourceGuard struct{}

func (resourceGuard) Read(next http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Header.Get("X-Test-Session") != "admin" {
			http.Error(w, "unauthenticated", 401)
			return
		}
		next.ServeHTTP(w, r)
	})
}
func (g resourceGuard) Write(next http.Handler) http.Handler {
	return g.Read(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Header.Get("Origin") != "https://approved" || r.Header.Get("X-CSRF-Token") != "valid" {
			http.Error(w, "forbidden", 403)
			return
		}
		next.ServeHTTP(w, r)
	}))
}
func TestResourceHTTPValidationAndGuards(t *testing.T) {
	node := domain.ID("node_" + strings.Repeat("a", 32))
	id := "resq_" + strings.Repeat("b", 32)
	mux := http.NewServeMux()
	ch := new(channel.Server)
	resourceRoutes(mux, resourceGuard{}, ch, func(context.Context, domain.ID) (domain.Node, error) { return domain.Node{}, nil })
	base := "/api/v1/nodes/" + string(node) + "/resources"
	for _, tc := range []struct {
		method, path, body string
		auth, csrf         bool
		status             int
		code               string
	}{
		{"GET", base, "", false, false, 401, ""},
		{"POST", base + "/query", `{"request_id":"` + id + `"}`, true, false, 403, ""},
		{"POST", base + "/query", `{"request_id":"` + id + `","window_ms":1}`, true, true, 400, "INVALID_ARGUMENT"},
		{"POST", base + "/query", `{"request_id":"` + id + `","window_ms":null}`, true, true, 400, "INVALID_ARGUMENT"},
		{"POST", base + "/query", `{"request_id":"` + id + `","window_ms":1000,"path":"/etc/shadow"}`, true, true, 400, "INVALID_ARGUMENT"},
		{"POST", base + "/query", `{"request_id":"` + id + `","window_ms":1000,"window_ms":2000}`, true, true, 400, "INVALID_ARGUMENT"},
		{"GET", base + "?request_id=bad", "", true, false, 400, "INVALID_ARGUMENT"},
		{"DELETE", base + "/queries/" + id, "", true, false, 403, ""},
	} {
		r := httptest.NewRequest(tc.method, tc.path, strings.NewReader(tc.body))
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
		if w.Code != tc.status || tc.code != "" && !strings.Contains(w.Body.String(), tc.code) {
			t.Fatalf("%s %s: %d %s", tc.method, tc.body, w.Code, w.Body.String())
		}
	}
}
