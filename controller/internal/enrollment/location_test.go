package enrollment

import (
	"context"
	"crypto/tls"
	"crypto/x509"
	"database/sql"
	"encoding/json"
	"github.com/nicccce/meshstrata/controller/internal/storage/dbgen"
	"github.com/nicccce/meshstrata/internal/domain"
	"io"
	"net/http"
	"net/http/httptest"
	"reflect"
	"strings"
	"sync/atomic"
	"testing"
	"time"
)

type locationTransport func(*http.Request) (*http.Response, error)

func (f locationTransport) RoundTrip(r *http.Request) (*http.Response, error) { return f(r) }
func enableLocation(t *testing.T, f *fixture) {
	t.Helper()
	enabled := true
	token := "owned-test-provider-token"
	v, e := f.s.SaveLocationSettings(context.Background(), LocationSettingsInput{ExpectedRevision: 1, Enabled: &enabled, Token: &token})
	if e != nil || !v.Configured || !v.Enabled {
		t.Fatal(v, e)
	}
	raw, _ := json.Marshal(v)
	if strings.Contains(string(raw), token) {
		t.Fatal("credential echoed")
	}
}
func source(t *testing.T, f *fixture, id domain.ID, ip string) {
	t.Helper()
	if e := f.db.Write(context.Background(), func(q *dbgen.Queries) error {
		return q.B13ObserveSource(context.Background(), dbgen.B13ObserveSourceParams{ID: string(id), ObservedSourceIp: sql.NullString{String: ip, Valid: true}})
	}); e != nil {
		t.Fatal(e)
	}
}
func lookupResponse(ip string) *http.Response {
	return &http.Response{StatusCode: 200, Body: io.NopCloser(strings.NewReader(`{"ip":"` + ip + `","geo":{"country":"Local fixture","city":"Controlled City"}}`)), Header: http.Header{}}
}
func TestLocationPublicBoundary(t *testing.T) {
	for _, v := range []string{"127.0.0.1", "::1", "10.0.0.1", "100.64.1.1", "192.0.0.9", "192.0.2.1", "198.51.100.1", "203.0.113.1", "169.254.1.1", "224.1.1.1", "240.0.0.1", "2001:db8::1", "2001::1", "2002::1", "64:ff9b::808:808", "3fff::1", "fc00::1", "fe80::1%eth0", "host.example", "https://8.8.8.8", "8.8.8.8@evil", ""} {
		if publicLocationIP(v) != "" {
			t.Fatal("special/non-IP allowed", v)
		}
	}
	for _, v := range []string{"8.8.8.8", "1.1.1.1", "2606:4700:4700::1111"} {
		if publicLocationIP(v) != v {
			t.Fatal("public rejected", v)
		}
	}
}
func TestLocationCacheExpiryAddressManualAndRuntime(t *testing.T) {
	f := setup(t)
	ctx := context.Background()
	enableLocation(t, f)
	m := issue(t, f, "auto")
	source(t, f, m.NodeID, "8.8.8.8")
	before, _ := f.s.Get(ctx, m.NodeID)
	var calls atomic.Int32
	f.s.options.LocationTransport = locationTransport(func(r *http.Request) (*http.Response, error) {
		calls.Add(1)
		if r.URL.Host != "api.ipinfo.io" || r.URL.Scheme != "https" || r.URL.RawQuery != "" || r.Header.Get("Authorization") != "Bearer owned-test-provider-token" {
			t.Fatal("provider boundary")
		}
		return lookupResponse(strings.TrimPrefix(r.URL.Path, "/lookup/")), nil
	})
	f.s.reconcileLocations(ctx)
	v, e := f.s.Location(ctx, m.NodeID)
	if e != nil || v.State != "located" || v.Metadata.City != "Controlled City" || v.Metadata.Revision != 2 || v.Source != "ipinfo" {
		t.Fatal(v, e)
	}
	f.s.reconcileLocations(ctx)
	if calls.Load() != 1 {
		t.Fatal("cache miss")
	}
	// A second node uses the same persisted IP cache without a provider request.
	n := issue(t, f, "cache-sharing")
	source(t, f, n.NodeID, "8.8.8.8")
	f.s.reconcileLocations(ctx)
	if calls.Load() != 1 {
		t.Fatal("shared cache")
	}
	source(t, f, m.NodeID, "1.1.1.1")
	stale, _ := f.s.Location(ctx, m.NodeID)
	if stale.State != "stale" || stale.Metadata.Country != "" {
		t.Fatal("old address shown", stale)
	}
	f.s.reconcileLocations(ctx)
	if calls.Load() != 2 {
		t.Fatal("address cache not invalidated")
	}
	f.now.Add(int64(25 * time.Hour / time.Second))
	f.s.reconcileLocations(ctx)
	if calls.Load() != 4 {
		t.Fatal("expiry did not requery", calls.Load())
	}
	v, _ = f.s.Location(ctx, m.NodeID)
	manual, e := f.s.UpdateMetadata(ctx, m.NodeID, MetadataInput{Mutation: domain.Mutation{ExpectedRevision: v.Metadata.Revision, IdempotencyKey: "explicit-clear"}, Country: "", City: "", Regulation: "strong_regulation", Tags: []string{"retain"}})
	if e != nil {
		t.Fatal(e)
	}
	f.s.reconcileLocations(ctx)
	v, _ = f.s.Location(ctx, m.NodeID)
	if v.State != "manual" || v.Metadata.Country != "" || v.Metadata.City != "" || !reflect.DeepEqual(v.Metadata, manual) || calls.Load() != 4 {
		t.Fatal("manual overwritten", v)
	}
	after, _ := f.s.Get(ctx, m.NodeID)
	if !reflect.DeepEqual(before, after) {
		t.Fatal("runtime projection changed")
	}
}
func TestLocationInflightFencesAndProviderErrors(t *testing.T) {
	for _, race := range []string{"manual", "address", "settings"} {
		t.Run(race, func(t *testing.T) {
			f := setup(t)
			ctx := context.Background()
			enableLocation(t, f)
			m := issue(t, f, race)
			source(t, f, m.NodeID, "8.8.8.8")
			f.s.options.LocationTransport = locationTransport(func(r *http.Request) (*http.Response, error) {
				switch race {
				case "manual":
					_, e := f.s.UpdateMetadata(ctx, m.NodeID, MetadataInput{Mutation: domain.Mutation{ExpectedRevision: 1, IdempotencyKey: "concurrent"}, Country: "", City: "", Regulation: "weak_regulation", Tags: []string{"manual"}})
					if e != nil {
						t.Fatal(e)
					}
				case "address":
					source(t, f, m.NodeID, "1.1.1.1")
				case "settings":
					enabled := false
					_, e := f.s.SaveLocationSettings(ctx, LocationSettingsInput{ExpectedRevision: 2, Enabled: &enabled})
					if e != nil {
						t.Fatal(e)
					}
				}
				return lookupResponse("8.8.8.8"), nil
			})
			f.s.processLocation(ctx, m.NodeID)
			v, e := f.s.Location(ctx, m.NodeID)
			if e != nil || v.Source == "ipinfo" || v.Metadata.Country != "" {
				t.Fatal("late provider overwrote concurrent write", v, e)
			}
		})
	}
	for _, status := range []int{401, 403, 429, 500, 302, 200} {
		t.Run(http.StatusText(status), func(t *testing.T) {
			f := setup(t)
			ctx := context.Background()
			enableLocation(t, f)
			m := issue(t, f, "errors")
			source(t, f, m.NodeID, "8.8.8.8")
			var calls int
			f.s.options.LocationTransport = locationTransport(func(r *http.Request) (*http.Response, error) {
				calls++
				return &http.Response{StatusCode: status, Header: http.Header{"Location": []string{"https://evil.invalid/"}}, Body: io.NopCloser(strings.NewReader(`{"token":"owned-test-provider-token","country":"Lite has no city"}`))}, nil
			})
			f.s.reconcileLocations(ctx)
			v, _ := f.s.Location(ctx, m.NodeID)
			if v.State != "failed" || v.ErrorCode == "" || v.Metadata.Country != "" {
				t.Fatal(v)
			}
			raw, _ := json.Marshal(v)
			if strings.Contains(string(raw), "owned-test-provider-token") {
				t.Fatal("raw provider body escaped")
			}
			f.s.reconcileLocations(ctx)
			if calls != 1 {
				t.Fatal("failure retry unbounded")
			}
		})
	}
}
func TestLocationCASQueueAndSettingsEncryption(t *testing.T) {
	f := setup(t)
	ctx := context.Background()
	enableLocation(t, f)
	m := issue(t, f, "queue")
	source(t, f, m.NodeID, "8.8.8.8")
	v, e := f.s.RequestLocation(ctx, m.NodeID, LocationRequest{Mutation: domain.Mutation{ExpectedRevision: 1, IdempotencyKey: "queue"}, IP: "8.8.8.8"})
	if e != nil || v.State != "queued" {
		t.Fatal(v, e)
	}
	_, e = f.s.RequestLocation(ctx, m.NodeID, LocationRequest{Mutation: domain.Mutation{ExpectedRevision: 1, IdempotencyKey: "stale"}, IP: "1.1.1.1"})
	code(t, e, domain.RevisionConflict)
	_, e = f.s.RequestLocation(ctx, m.NodeID, LocationRequest{Mutation: domain.Mutation{ExpectedRevision: 1, IdempotencyKey: "queue"}, IP: "1.1.1.1"})
	code(t, e, domain.IdempotencyConflict)
	_, e = f.s.RequestLocation(ctx, m.NodeID, LocationRequest{Mutation: domain.Mutation{ExpectedRevision: 1, IdempotencyKey: "queue"}, IP: "8.8.8.8"})
	if e != nil {
		t.Fatal("exact request replay", e)
	}
	enabled := true
	replacement := "new-private-token"
	_, e = f.s.SaveLocationSettings(ctx, LocationSettingsInput{ExpectedRevision: 1, Enabled: &enabled, Token: &replacement})
	code(t, e, domain.RevisionConflict)
	if e = f.db.Read(ctx, func(q *dbgen.Queries) error {
		cfg, e := q.B13LocationSettings(ctx)
		if e != nil {
			return e
		}
		cred, e := q.B01GetCredential(ctx, dbgen.B01GetCredentialParams{ID: cfg.CredentialRef.String, Purpose: "location_api"})
		if strings.Contains(string(cred.Ciphertext), "owned-test-provider-token") {
			t.Fatal("plaintext credential")
		}
		return e
	}); e != nil {
		t.Fatal(e)
	}
}

func TestLocationRestartRecoversPendingAndStoredCache(t *testing.T) {
	f := setup(t)
	ctx := context.Background()
	enableLocation(t, f)
	m := issue(t, f, "restart")
	source(t, f, m.NodeID, "8.8.8.8")
	transport := locationTransport(func(r *http.Request) (*http.Response, error) { return lookupResponse("8.8.8.8"), nil })
	f.s.options.LocationTransport = transport
	// Simulate a stopped process after admission but before provider completion.
	if e := f.db.Write(ctx, func(q *dbgen.Queries) error {
		return q.B13SaveLocation(ctx, dbgen.B13SaveLocationParams{NodeID: string(m.NodeID), Ip: "8.8.8.8", MetadataRevision: 1, SettingsRevision: 2, State: "pending", RequestedAt: stamp(f.s.options.Now())})
	}); e != nil {
		t.Fatal(e)
	}
	restarted, e := New(NewRepository(f.db), f.cipher, f.guard, f.s.options)
	if e != nil {
		t.Fatal(e)
	}
	restarted.reconcileLocations(ctx)
	v, e := restarted.Location(ctx, m.NodeID)
	if e != nil || v.State != "located" {
		t.Fatal("pending not recovered", v, e)
	}
	// Reloading the service retains settings and IP cache. No network needed.
	fresh, e := New(NewRepository(f.db), f.cipher, f.guard, f.s.options)
	if e != nil {
		t.Fatal(e)
	}
	settings, e := fresh.LocationSettings(ctx)
	if e != nil || !settings.Configured || !settings.Enabled || settings.Revision != 2 {
		t.Fatal("settings not persistent", settings, e)
	}
	fresh.options.LocationTransport = locationTransport(func(r *http.Request) (*http.Response, error) { t.Fatal("persisted cache ignored"); return nil, nil })
	n := issue(t, f, "restart-cache")
	source(t, f, n.NodeID, "8.8.8.8")
	fresh.reconcileLocations(ctx)
	v, e = fresh.Location(ctx, n.NodeID)
	if e != nil || v.State != "located" {
		t.Fatal("cache not persistent", v, e)
	}
	stopped, cancel := context.WithCancel(ctx)
	cancel()
	if e = fresh.RunLocations(stopped); e != context.Canceled {
		t.Fatal("worker did not stop", e)
	}
}

func TestLocationOnlyAuthenticatedSocketAddressTriggers(t *testing.T) {
	f := setup(t)
	ctx := context.Background()
	enableLocation(t, f)
	m := issue(t, f, "socket")
	_, csrPEM := csr(t)
	identity, e := f.s.Enroll(ctx, m.Token, csrPEM)
	if e != nil {
		t.Fatal(e)
	}
	cert := certificate(t, identity)
	handler := f.s.NodeHandler(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { w.WriteHeader(204) }))
	request := func(ip string, authenticated bool) int {
		r := httptest.NewRequest("GET", "https://localhost/control/v1", nil)
		r.RemoteAddr = ip + ":19000"
		r.Header.Set("X-Forwarded-For", "1.1.1.1")
		if authenticated {
			r.TLS = &tls.ConnectionState{PeerCertificates: []*x509.Certificate{cert}}
		}
		w := httptest.NewRecorder()
		handler.ServeHTTP(w, r)
		return w.Code
	}
	if request("8.8.8.8", false) != 401 {
		t.Fatal("missing identity accepted")
	}
	v, _ := f.s.Location(ctx, m.NodeID)
	if v.IP != "" {
		t.Fatal("untrusted source stored")
	}
	if request("8.8.8.8", true) != 204 {
		t.Fatal("authenticated socket")
	}
	v, _ = f.s.Location(ctx, m.NodeID)
	if v.IP != "8.8.8.8" || v.AddressSource != "observed_source_ip" {
		t.Fatal("forwarded header used", v)
	}
	if request("1.1.1.1", true) != 204 {
		t.Fatal("changed address")
	}
	v, _ = f.s.Location(ctx, m.NodeID)
	if v.IP != "1.1.1.1" {
		t.Fatal("new socket address not selected", v)
	}
}
