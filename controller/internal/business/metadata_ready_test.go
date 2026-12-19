package business

import (
	"bytes"
	"context"
	"encoding/base64"
	"encoding/json"
	"github.com/nicccce/meshstrata/controller/internal/enrollment"
	"github.com/nicccce/meshstrata/controller/internal/secrets"
	"github.com/nicccce/meshstrata/controller/internal/storage/dbgen"
	"github.com/nicccce/meshstrata/internal/control"
	"github.com/nicccce/meshstrata/internal/domain"
	"io"
	"net/http"
	"net/http/httptest"
	"net/netip"
	"strings"
	"testing"
	"time"
)

func TestMetadataLeavesCurrentReadyAndApprovedPinsUnchanged(t *testing.T) {
	s, h := fixture(t)
	ctx := context.Background()
	now := time.Now().UTC()
	cipher, e := secrets.New(secrets.Options{CurrentKeyID: "test", Keys: map[string][]byte{"test": bytes.Repeat([]byte{7}, 32)}})
	if e != nil {
		t.Fatal(e)
	}
	nodes, e := enrollment.New(enrollment.NewRepository(s.DB), cipher, testGuard{}, enrollment.Options{ControllerURL: "https://localhost:9443", ServerNames: []string{"localhost"}, Now: func() time.Time { return now }, LocationTransport: readyLocationTransport{}})
	if e != nil {
		t.Fatal(e)
	}
	m, e := nodes.Issue(ctx, "", enrollment.IssueRequest{ExpectedRevision: 0, IdempotencyKey: "ready-metadata", Name: "node", Mode: "direct", Role: "node", ControlAddress: "8.8.8.8", ProxyAddress: "127.0.0.1"})
	if e != nil {
		t.Fatal(e)
	}
	session := domain.ID("session_11111111111111111111111111111111")
	s.SetupNow = func() time.Time { return now }
	s.SetupProbes = []netip.AddrPort{netip.MustParseAddrPort("127.0.0.1:19444")}
	s.SetupSession = func(domain.ID) domain.ID { return session }
	path := "/api/v1/nodes/" + string(m.NodeID)
	readSetup := func(method, suffix string, body any) []byte {
		raw, _ := json.Marshal(body)
		r := httptest.NewRequest(method, path+suffix, bytes.NewReader(raw))
		r.Header.Set("Content-Type", "application/json")
		r.Header.Set("Test-Session", "yes")
		r.Header.Set("Origin", "https://admin.test")
		r.Header.Set("X-CSRF-Token", "test")
		w := httptest.NewRecorder()
		h.ServeHTTP(w, r)
		if w.Code != 200 && w.Code != 202 {
			t.Fatalf("setup status %d: %s", w.Code, w.Body.String())
		}
		return w.Body.Bytes()
	}
	choices := control.SetupChoices{Protocol: domain.VLESS, ListenAddress: "127.0.0.1", PoolFirst: 19000, PoolLast: 19003, AdvertiseHost: "127.0.0.1", RealityDestination: "127.0.0.1:19443", ServerNames: []string{"test.local"}, DNS: control.SetupDNS{Bootstrap: []string{"127.0.0.1"}, Resolvers: []string{"127.0.0.1"}}, Canary: control.SetupCanary{Host: "127.0.0.1", Port: 19444}, AllowedNextNodes: []domain.ID{}}
	var plan control.SetupPlan
	json.Unmarshal(readSetup("POST", "/setup-plan", map[string]any{"expected_revision": 1, "idempotency_key": "plan", "contract": control.SetupContract, "choices": choices}), &plan)
	reality := control.SetupReality{Material: control.LocalMaterial{ID: "material_11111111111111111111111111111111", Purpose: "reality_private_key"}, Pubkey: base64.RawURLEncoding.EncodeToString(bytes.Repeat([]byte{1}, 32)), ShortIDs: []string{"abcd"}}
	dns, sockets, endpoint, e := control.SetupCandidate(plan, reality)
	if e != nil {
		t.Fatal(e)
	}
	report := control.SetupReport{Contract: control.SetupContract, Plan: plan.Plan, Report: control.Pin{ID: "report_11111111111111111111111111111111", Revision: 1}, NodeRevision: 1, ApprovedChoicesDigest: plan.Plan.Digest, Reality: reality, EndpointPublic: endpoint, ApprovedDNS: dns, ApprovedSockets: sockets, TopologyDigest: strings.Repeat("a", 64), Canary: choices.Canary, CreatedAt: now}
	report.Report.Digest, _ = report.Digest()
	receipt, e := s.RecordSetupReport(control.WithSession(ctx, session), m.NodeID, report)
	if e != nil || receipt.State != "accepted" {
		t.Fatal("report", e)
	}
	readSetup("POST", "/setup-apply", map[string]any{"expected_revision": 1, "idempotency_key": "apply", "contract": control.SetupContract, "plan": plan.Plan, "report": report.Report})
	e = s.DB.Write(ctx, func(q *dbgen.Queries) error {
		rawDNS, _ := json.Marshal(dns)
		if e := q.I03PutInventory(ctx, dbgen.I03PutInventoryParams{NodeID: string(m.NodeID), NodeRevision: 2, DnsDigest: dns.Pin.Digest, Dns: rawDNS, Loops: []byte("[]"), ObservedAt: now.Format(time.RFC3339Nano), ExpiresAt: now.Add(time.Minute).Format(time.RFC3339Nano)}); e != nil {
			return e
		}
		ss := sockets[0]
		raw, _ := json.Marshal(ss.Spec)
		if e := q.I03PutSocket(ctx, dbgen.I03PutSocketParams{NodeID: string(m.NodeID), ConfigID: string(ss.Pin.ID), ConfigRevision: int64(ss.Pin.Revision), ConfigDigest: ss.Pin.Digest, Spec: raw, Protocol: "vless", BusinessUdp: "not_checked", PoolFirst: int64(ss.PoolFirst), PoolLast: int64(ss.PoolLast)}); e != nil {
			return e
		}
		return q.I03PutInterface(ctx, dbgen.I03PutInterfaceParams{NodeID: string(m.NodeID), Name: "lo", Address: "127.0.0.1", Up: 1})
	})
	if e != nil {
		t.Fatal(e)
	}
	before := readSetup("GET", "/setup", nil)
	if !bytes.Contains(before, []byte(`"state":"ready"`)) {
		t.Fatal("fixture is not current ready")
	}
	enabled := true
	token := "owned-ready-provider-token"
	if _, e := nodes.SaveLocationSettings(ctx, enrollment.LocationSettingsInput{ExpectedRevision: 1, Enabled: &enabled, Token: &token}); e != nil {
		t.Fatal(e)
	}
	workerCtx, cancel := context.WithCancel(ctx)
	defer cancel()
	go nodes.RunLocations(workerCtx)
	deadline := time.Now().Add(2 * time.Second)
	var located enrollment.NodeLocation
	for time.Now().Before(deadline) {
		located, e = nodes.Location(ctx, m.NodeID)
		if e == nil && located.State == "located" {
			break
		}
		time.Sleep(10 * time.Millisecond)
	}
	if located.State != "located" || located.Metadata.City != "Controlled City" {
		t.Fatal("automatic lookup", located, e)
	}
	if !bytes.Equal(before, readSetup("GET", "/setup", nil)) {
		t.Fatal("automatic location changed ready/pins")
	}
	request(t, nodes.ManagementHandler(), "PATCH", path+"/metadata", enrollment.MetadataInput{Mutation: domain.Mutation{ExpectedRevision: located.Metadata.Revision, IdempotencyKey: "display"}, Country: "中国", City: "上海", Regulation: "strong_regulation", Tags: []string{"生产"}}, 200)
	after := readSetup("GET", "/setup", nil)
	if !bytes.Equal(before, after) {
		t.Fatal("metadata edit invalidated ready or changed approved public pins")
	}
	request(t, nodes.ManagementHandler(), "PATCH", path+"/metadata", map[string]any{"expected_revision": located.Metadata.Revision + 1, "idempotency_key": "rename-display", "name": "上海节点-01"}, 200)
	afterRename := readSetup("GET", "/setup", nil)
	if !bytes.Equal(before, afterRename) {
		t.Fatal("display rename invalidated ready or changed approved public pins")
	}
	gotNode, e := nodes.Get(ctx, m.NodeID)
	if e != nil || gotNode.Name != "上海节点-01" {
		t.Fatalf("display rename did not persist: %+v, err=%v", gotNode, e)
	}
}

// The provider cannot reach any network; only display values enter this fixture.
type readyLocationTransport struct{}

func (readyLocationTransport) RoundTrip(r *http.Request) (*http.Response, error) {
	return &http.Response{StatusCode: 200, Header: http.Header{}, Body: io.NopCloser(strings.NewReader(`{"ip":"8.8.8.8","geo":{"country":"Fixture","city":"Controlled City"}}`))}, nil
}
