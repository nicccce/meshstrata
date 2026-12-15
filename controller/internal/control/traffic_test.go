package control

import (
	"context"
	"crypto/tls"
	"crypto/x509"
	"fmt"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"

	protocol "github.com/nicccce/meshstrata/internal/control"
	"github.com/nicccce/meshstrata/internal/domain"
)

type trafficIdentity domain.ID

func (id trafficIdentity) Authenticate(context.Context, *x509.Certificate) (domain.ID, error) {
	return domain.ID(id), nil
}

func TestTrafficReportAuthenticatesAndRejectsUnscopedInput(t *testing.T) {
	now := time.Date(2026, 12, 14, 12, 0, 0, 0, time.UTC)
	slot := protocol.TrafficSlot(now)
	node := domain.ID("node_00000000000000000000000000000001")
	calls := 0
	s, err := New(Options{Authenticator: trafficIdentity(node), Now: func() time.Time { return now },
		RecordTraffic: func(_ context.Context, id domain.ID, report protocol.TrafficReport) error {
			if id != node || report.Slot != slot {
				t.Fatalf("handler did not bind the report to the authenticated node: %s, %+v", id, report)
			}
			calls++
			return nil
		}})
	if err != nil {
		t.Fatal(err)
	}
	valid := fmt.Sprintf(`{"slot":%d,"network_ok":true,"entries_ok":false,"interfaces":[{"name":"eth0","received_bytes":3,"transmitted_bytes":5}],"entries":[]}`, slot)
	for _, tc := range []struct {
		name, path, body string
		cert             bool
		want             int
	}{
		{"no client certificate", protocol.TrafficHistoryPath, valid, false, http.StatusUnauthorized},
		{"caller supplied node", protocol.TrafficHistoryPath, `{"node_id":"different",` + valid[1:], true, http.StatusBadRequest},
		{"duplicate slot", protocol.TrafficHistoryPath, fmt.Sprintf(`{"slot":%d,`, slot) + valid[1:], true, http.StatusBadRequest},
		{"out of window", protocol.TrafficHistoryPath, strings.Replace(valid, fmt.Sprint(slot), fmt.Sprint(slot-3), 1), true, http.StatusBadRequest},
		{"query", protocol.TrafficHistoryPath + "?unexpected=1", valid, true, http.StatusBadRequest},
		{"authorized delta", protocol.TrafficHistoryPath, valid, true, http.StatusNoContent},
	} {
		t.Run(tc.name, func(t *testing.T) {
			r := httptest.NewRequest(http.MethodPost, tc.path, strings.NewReader(tc.body))
			r.Header.Set("Content-Type", "application/json")
			if tc.cert {
				r.TLS = &tls.ConnectionState{PeerCertificates: []*x509.Certificate{{}}}
			}
			w := httptest.NewRecorder()
			s.Handler().ServeHTTP(w, r)
			if w.Code != tc.want {
				t.Fatalf("got status %d, want %d", w.Code, tc.want)
			}
		})
	}
	if calls != 1 {
		t.Fatalf("invalid requests reached storage: %d calls", calls)
	}
}
