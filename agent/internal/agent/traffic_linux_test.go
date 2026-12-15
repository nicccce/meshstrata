package agent

import (
	"context"
	"errors"
	"io"
	"net/http"
	"strings"
	"testing"

	"github.com/nicccce/meshstrata/agent/internal/mihomo"
	"github.com/nicccce/meshstrata/agent/internal/resources"
	execution "github.com/nicccce/meshstrata/agent/internal/runtime"
	"github.com/nicccce/meshstrata/internal/control"
)

type roundTripFunc func(*http.Request) (*http.Response, error)

func (f roundTripFunc) RoundTrip(req *http.Request) (*http.Response, error) { return f(req) }

func TestTrafficRetryUsesSameReportOnlyForRecoverableFailures(t *testing.T) {
	for _, test := range []struct {
		name   string
		status int
		fail   bool
		calls  int
	}{{"server failure", 503, false, 2}, {"connection failure", 0, true, 2}, {"unsupported controller", 404, false, 1}, {"success", 204, false, 1}} {
		t.Run(test.name, func(t *testing.T) {
			var requests []string
			client := &http.Client{Transport: roundTripFunc(func(req *http.Request) (*http.Response, error) {
				data, err := io.ReadAll(req.Body)
				if err != nil {
					t.Fatal(err)
				}
				requests = append(requests, string(data))
				if test.fail {
					return nil, errors.New("offline")
				}
				return &http.Response{StatusCode: test.status, Body: io.NopCloser(strings.NewReader("")), Header: http.Header{}}, nil
			})}
			report := control.TrafficReport{Slot: 1234, Interfaces: []control.TrafficInterface{}, Entries: []control.TrafficEntry{}}
			sendTrafficWithRetry(context.Background(), client, "https://127.0.0.1/control/v1/usage/history", report)
			if len(requests) != test.calls || len(requests) == 2 && requests[0] != requests[1] {
				t.Fatal("unexpected retry count or report contents", requests)
			}
		})
	}
}

func TestTrafficNetworkBaselineResetAndGaps(t *testing.T) {
	s := &trafficSampler{}
	rows := []resources.NetworkCounter{{Name: "eth0", Index: 2, RX: 100, TX: 200, Valid: true}}
	got, ok := s.network(10, rows, nil)
	if !ok || got[0].ReceivedBytes != nil {
		t.Fatal("initial reading must establish a baseline")
	}
	rows[0].RX, rows[0].TX = 160, 300
	got, ok = s.network(11, rows, nil)
	if !ok || *got[0].ReceivedBytes != 60 || *got[0].TransmittedBytes != 100 {
		t.Fatal("wrong interface delta", got)
	}
	rows[0].RX = 1
	got, _ = s.network(12, rows, nil)
	if got[0].ReceivedBytes != nil {
		t.Fatal("counter reset treated as traffic")
	}
	rows[0].RX++
	got, _ = s.network(14, rows, nil)
	if got[0].ReceivedBytes != nil {
		t.Fatal("missing minute counted as an exact interval")
	}
	if got, ok = s.network(15, nil, errors.New("network unavailable")); ok || len(got) != 0 {
		t.Fatal("failed read must report missing coverage")
	}
	got, _ = s.network(16, rows, nil)
	if got[0].ReceivedBytes != nil {
		t.Fatal("read after outage needs a fresh baseline")
	}
}

func TestTrafficConnectionDeltaKeepsIdentitiesSeparate(t *testing.T) {
	a := control.UsageIdentity{EntryID: "entry_11111111111111111111111111111111", IdentityID: "identity_11111111111111111111111111111111", Generation: 1}
	b := control.UsageIdentity{EntryID: "entry_22222222222222222222222222222222", IdentityID: "identity_22222222222222222222222222222222", Generation: 1}
	row := func(id, listener, up, down string) mihomo.UsageConnection {
		return mihomo.UsageConnection{ID: id, ListenerID: listener, Stats: control.UsageStats{Connections: "1", Uploaded: up, Downloaded: down}}
	}
	current := execution.TrafficSnapshot{ProcessStart: "10/100", Listeners: map[string]control.UsageIdentity{"a": a, "b": b}, Connections: []mihomo.UsageConnection{row("one", "a", "10", "20"), row("two", "b", "30", "40")}}
	s := &trafficSampler{}
	got, ok := s.entries(10, current, nil)
	if !ok || got[0].UploadedBytes != nil || got[1].UploadedBytes != nil {
		t.Fatal("initial reading must establish a baseline")
	}
	current.Connections = []mihomo.UsageConnection{row("one", "a", "16", "30"), row("new", "a", "5", "7"), row("two", "b", "50", "60")}
	got, ok = s.entries(11, current, nil)
	if !ok || *got[0].UploadedBytes != 11 || *got[0].DownloadedBytes != 17 || *got[1].UploadedBytes != 20 || *got[1].DownloadedBytes != 20 {
		t.Fatal("wrong per-entry deltas", got)
	}
	current.Connections[0] = row("one", "a", "1", "1")
	got, _ = s.entries(12, current, nil)
	if got[0].UploadedBytes != nil || got[1].UploadedBytes == nil {
		t.Fatal("reset should only remove affected identity coverage")
	}
	current.ProcessStart = "10/101"
	got, _ = s.entries(13, current, nil)
	if got[0].UploadedBytes != nil || got[1].UploadedBytes != nil {
		t.Fatal("new kernel needs a baseline")
	}
	got, _ = s.entries(15, current, nil)
	if got[0].UploadedBytes != nil || got[1].UploadedBytes != nil {
		t.Fatal("missing minute needs a baseline")
	}
}
