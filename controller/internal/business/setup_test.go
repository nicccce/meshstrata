package business

import (
	"bytes"
	"context"
	"encoding/base64"
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"net/netip"
	"strings"
	"testing"
	"time"

	"github.com/nicccce/meshstrata/controller/internal/storage/dbgen"
	"github.com/nicccce/meshstrata/internal/control"
	"github.com/nicccce/meshstrata/internal/domain"
)

func TestSetupPlanReportApplyCASExpiryAndSafeDTO(t *testing.T) {
	s, h := fixture(t)
	ctx := context.Background()
	now := time.Now().UTC()
	s.SetupNow = func() time.Time { return now }
	node := domain.ID("node_11111111111111111111111111111111")
	other := domain.ID("node_22222222222222222222222222222222")
	for _, id := range []domain.ID{node, other} {
		if e := s.DB.Write(ctx, func(q *dbgen.Queries) error {
			return q.CreateNode(ctx, dbgen.CreateNodeParams{ID: string(id), Name: "setup", ConnectionMode: "direct", Role: "node", ControlAddress: "127.0.0.1", UpdatedAt: now.Format(time.RFC3339Nano)})
		}); e != nil {
			t.Fatal(e)
		}
	}
	choices := control.SetupChoices{Protocol: domain.VLESS, ListenAddress: "127.0.0.1", PoolFirst: 19000, PoolLast: 19002, AdvertiseHost: "127.0.0.1", RealityDestination: "127.0.0.1:19443", ServerNames: []string{"test.local"}, DNS: control.SetupDNS{Bootstrap: []string{"127.0.0.1"}, Resolvers: []string{"127.0.0.1"}}, Canary: control.SetupCanary{Host: "127.0.0.1", Port: 19444}, AllowedNextNodes: []domain.ID{other}}
	s.SetupProbes = []netip.AddrPort{netip.MustParseAddrPort("127.0.0.1:19444")}
	path := "/api/v1/nodes/" + string(node)
	request(t, h, "GET", path+"/setup", nil, 200)
	in := setupPlanInput{Mutation: domain.Mutation{ExpectedRevision: 1, IdempotencyKey: "plan"}, Contract: control.SetupContract, Choices: choices}
	raw := request(t, h, "POST", path+"/setup-plan", in, 200)
	b, _ := json.Marshal(raw)
	var plan control.SetupPlan
	if control.DecodeSetupJSON(b, &plan) != nil {
		t.Fatal("bad plan")
	}
	if plan.Plan.Revision <= 1 {
		t.Fatal("plan did not allocate fresh DNS revision")
	}
	replay := request(t, h, "POST", path+"/setup-plan", in, 200)
	if !bytes.Equal(raw["plan"], replay["plan"]) {
		t.Fatal("plan replay")
	}
	in.Choices.PoolLast++
	request(t, h, "POST", path+"/setup-plan", in, 409)
	in.Choices = choices
	in.IdempotencyKey = "new"
	in.ExpectedRevision = 2
	request(t, h, "POST", path+"/setup-plan", in, 409)
	reality := control.SetupReality{Material: control.LocalMaterial{ID: "material_11111111111111111111111111111111", Purpose: "reality_private_key"}, Pubkey: base64.RawURLEncoding.EncodeToString(bytes.Repeat([]byte{1}, 32)), ShortIDs: []string{"0123456789abcdef"}}
	dns, socks, ep, e := control.SetupCandidate(plan, reality)
	if e != nil {
		t.Fatal(e)
	}
	r := control.SetupReport{Contract: control.SetupContract, Plan: plan.Plan, Report: control.Pin{ID: "report_11111111111111111111111111111111", Revision: 1}, NodeRevision: 1, ApprovedChoicesDigest: plan.Plan.Digest, Reality: reality, EndpointPublic: ep, ApprovedDNS: dns, ApprovedSockets: socks, TopologyDigest: strings.Repeat("a", 64), Canary: choices.Canary, CreatedAt: now}
	r.Report.Digest, _ = r.Digest()
	if _, e = s.RecordSetupReport(ctx, node, r); e == nil {
		t.Fatal("unauthenticated session")
	}
	ctx = control.WithSession(ctx, "session_11111111111111111111111111111111")
	s.SetupSession = func(domain.ID) domain.ID { return control.SessionFromContext(ctx) }
	rr, e := s.RecordSetupReport(ctx, other, r)
	if e != nil || rr.State != "rejected" {
		t.Fatal("cross-node accepted")
	}
	rr, e = s.RecordSetupReport(ctx, node, r)
	if e != nil || rr.State != "accepted" {
		t.Fatal("valid report", rr, e)
	}
	rr, e = s.RecordSetupReport(ctx, node, r)
	if e != nil || rr.State != "accepted" {
		t.Fatal("report replay")
	}
	changed := r
	changed.TopologyDigest = strings.Repeat("b", 64)
	changed.Report.Digest, _ = changed.Digest()
	rr, e = s.RecordSetupReport(ctx, node, changed)
	if e != nil || rr.State != "rejected" {
		t.Fatal("different report body accepted")
	}
	apply := setupApplyInput{Mutation: domain.Mutation{ExpectedRevision: 1, IdempotencyKey: "apply"}, Contract: control.SetupContract, Plan: plan.Plan, Report: r.Report}
	issuedAt := now
	now = plan.ExpiresAt
	request(t, h, "POST", path+"/setup-apply", apply, 409)
	now = issuedAt
	out := request(t, h, "POST", path+"/setup-apply", apply, 202)
	if string(out["node_revision"]) != "2" || string(out["state"]) != `"observing"` || string(out["prepared"]) != "null" {
		t.Fatal("applied masquerades ready")
	}
	again := request(t, h, "POST", path+"/setup-apply", apply, 202)
	if !reflectJSON(out, again) {
		t.Fatal("apply replay changed result")
	}
	rr, e = s.RecordSetupReport(ctx, node, r)
	if e != nil || rr.State != "accepted" {
		t.Fatal("lost receipt replay after apply")
	}
	apply.IdempotencyKey = "different"
	request(t, h, "POST", path+"/setup-apply", apply, 409)
	current, e := s.preparation(ctx, node)
	if e != nil || current.Revision != 2 || current.Sockets[0].Pin != socks[0].Pin || current.Dependencies == nil {
		t.Fatal("canonical preparation", e)
	}
	checkStatus := func(state string, revision domain.Revision) SetupStatus {
		t.Helper()
		status, e := s.setupStatus(ctx, node)
		if e != nil || status.State != state || status.NodeRevision != revision || (status.Prepared != nil) != (state == "ready") {
			t.Fatalf("setup status: want %s at revision %d, got %+v, err %v", state, revision, status, e)
		}
		return status
	}
	recordInventory := func(revision int64, expires time.Time) {
		t.Helper()
		rawDNS, _ := json.Marshal(dns)
		spec, _ := json.Marshal(socks[0].Spec)
		e := s.DB.Write(ctx, func(q *dbgen.Queries) error {
			if e := q.I03PutInventory(ctx, dbgen.I03PutInventoryParams{NodeID: string(node), NodeRevision: revision, DnsDigest: dns.Pin.Digest, Dns: rawDNS, Loops: []byte("[]"), ObservedAt: now.Format(time.RFC3339Nano), ExpiresAt: expires.Format(time.RFC3339Nano)}); e != nil {
				return e
			}
			if e := q.I03ClearSockets(ctx, string(node)); e != nil {
				return e
			}
			sock := socks[0]
			if e := q.I03PutSocket(ctx, dbgen.I03PutSocketParams{NodeID: string(node), ConfigID: string(sock.Pin.ID), ConfigRevision: int64(sock.Pin.Revision), ConfigDigest: sock.Pin.Digest, Spec: spec, Protocol: string(sock.Protocol), BusinessUdp: "not_checked", PoolFirst: int64(sock.PoolFirst), PoolLast: int64(sock.PoolLast)}); e != nil {
				return e
			}
			if e := q.I03ClearInterfaces(ctx, string(node)); e != nil {
				return e
			}
			return q.I03PutInterface(ctx, dbgen.I03PutInterfaceParams{NodeID: string(node), Name: "lo", Address: "127.0.0.1", Up: 1})
		})
		if e != nil {
			t.Fatal(e)
		}
	}
	recordRelease := func(revision int64) {
		t.Helper()
		task := fmt.Sprintf("task_%032d", revision)
		digest := strings.Repeat("d", 64)
		e := s.DB.Write(ctx, func(q *dbgen.Queries) error {
			if e := q.InsertTask(ctx, dbgen.InsertTaskParams{ID: task, Kind: string(domain.Publish), SubjectID: string(node), TargetRevision: revision, RequestDigest: digest, IdempotencyScope: "setup-test", IdempotencyKey: task, Deadline: now.Add(time.Minute).Format(time.RFC3339Nano), CreatedAt: now.Format(time.RFC3339Nano)}); e != nil {
				return e
			}
			rows, e := q.B04BumpNode(ctx, dbgen.B04BumpNodeParams{NodeID: string(node), Expected: revision - 1, Epoch: 1, Now: now.Format(time.RFC3339Nano)})
			if e != nil || rows != 1 {
				return fmt.Errorf("advance release revision: changed %d rows, err %v", rows, e)
			}
			if e := q.InsertTaskNode(ctx, dbgen.InsertTaskNodeParams{TaskID: task, NodeID: string(node), TargetRevision: revision, TargetDigest: digest, RevocationEpoch: 1}); e != nil {
				return e
			}
			if e := q.B04InsertTarget(ctx, dbgen.B04InsertTargetParams{TaskID: task, NodeID: string(node)}); e != nil {
				return e
			}
			return q.I03InsertV2Artifact(ctx, dbgen.I03InsertV2ArtifactParams{ID: fmt.Sprintf("artifact_%032d", revision), TaskID: task, NodeID: string(node), TargetRevision: revision, TargetDigest: digest, KeyID: "test", Ciphertext: []byte{1}})
		})
		if e != nil {
			t.Fatal(e)
		}
	}

	recordInventory(2, now.Add(time.Minute))
	checkStatus("ready", 2)
	recordRelease(3)
	recordRelease(4)
	checkStatus("observing", 4)

	// The original install approval expires independently of the live evidence.
	now = now.Add(31 * time.Minute)
	checkStatus("observing", 4)
	recordInventory(4, now)
	checkStatus("observing", 4)
	recordInventory(4, now.Add(time.Minute))
	ready := checkStatus("ready", 4)
	if len(ready.Prepared.AllowedNextNodes) != 1 || ready.Prepared.AllowedNextNodes[0] != other {
		t.Fatal("missing approved relay destination")
	}
	if ready.Prepared.Hop.NodeRevision != 4 || ready.Prepared.Preparation.PreparedRevision != 2 || ready.Prepared.Hop.Socket != socks[0].Pin || ready.Prepared.Hop.DNS != dns.Pin || ready.ExpiresAt == nil || ready.ExpiresAt.After(now) {
		t.Fatalf("release changed prepared pins or install deadline: %+v", ready)
	}
	rr, e = s.RecordSetupReport(ctx, node, r)
	if e != nil || rr.State != "rejected" || rr.Code != "SETUP_PLAN_STALE" {
		t.Fatal("expired report replay accepted", rr, e)
	}

	// Management edits remain stale even if a subsequent release is recorded.
	if e := s.DB.Write(ctx, func(q *dbgen.Queries) error {
		rows, e := q.RenameNode(ctx, dbgen.RenameNodeParams{ID: string(node), Revision: 4, Name: "updated setup", UpdatedAt: now.Format(time.RFC3339Nano)})
		if e != nil || rows != 1 {
			return fmt.Errorf("rename node: changed %d rows, err %v", rows, e)
		}
		return nil
	}); e != nil {
		t.Fatal(e)
	}
	recordRelease(6)
	recordInventory(6, now.Add(time.Minute))
	checkStatus("stale", 6)

	in.ExpectedRevision = 6
	in.IdempotencyKey = "next"
	nextPlan := request(t, h, "POST", path+"/setup-plan", in, 200)
	var nextPin control.Pin
	if json.Unmarshal(nextPlan["plan"], &nextPin) != nil || nextPin.Revision <= plan.Plan.Revision {
		t.Fatal("reapproval reused desired DNS revision")
	}
	rr, e = s.RecordSetupReport(ctx, node, r)
	if e != nil || rr.State != "rejected" || rr.Code != "SETUP_PLAN_STALE" {
		t.Fatal("old plan accepted")
	}
	now = now.Add(31 * time.Minute)
	status := checkStatus("stale", 6)
	public, _ := json.Marshal(status)
	for _, secret := range []string{"private_key_value", "enrollment_token", "management-identity", "BEGIN PRIVATE"} {
		if bytes.Contains(public, []byte(secret)) {
			t.Fatal("secret in DTO")
		}
	}
}
func reflectJSON(a, b any) bool {
	aa, _ := json.Marshal(a)
	bb, _ := json.Marshal(b)
	return bytes.Equal(aa, bb)
}
func TestSetupHTTPStrictTypesAuthentication(t *testing.T) {
	s, h := fixture(t)
	_ = s
	for _, body := range []string{`{"expected_revision":1,"expected_revision":1}`, `{"expected_revision":1,"idempotency_key":"a","contract":"meshstrata.setup.v1","choices":null}`, `{"Expected_revision":1,"idempotency_key":"a","contract":"meshstrata.setup.v1","choices":{}}`} {
		r := httptest.NewRequest("POST", "/api/v1/nodes/node_11111111111111111111111111111111/setup-plan", strings.NewReader(body))
		r.Header.Set("Content-Type", "application/json")
		r.Header.Set("Origin", "https://admin.test")
		r.Header.Set("X-CSRF-Token", "test")
		r.Header.Set("Test-Session", "yes")
		w := httptest.NewRecorder()
		h.ServeHTTP(w, r)
		if w.Code != 400 {
			t.Fatal("strict body", w.Code)
		}
	}
	for _, method := range []string{"GET", "POST"} {
		path := "/api/v1/nodes/node_11111111111111111111111111111111/setup"
		if method == "POST" {
			path += "-plan"
		}
		r := httptest.NewRequest(method, path, nil)
		w := httptest.NewRecorder()
		h.ServeHTTP(w, r)
		if w.Code != http.StatusUnauthorized {
			t.Fatal("unguarded setup")
		}
	}
}

func TestSetupDialAddressKeepsApprovedPublicAddress(t *testing.T) {
	if got := setupDialAddress("0.0.0.0", "203.0.113.10", []string{"10.0.0.2", "127.0.0.1"}); got != "203.0.113.10" {
		t.Fatal("public/NAT address silently replaced", got)
	}
	if got := setupDialAddress("127.0.0.1", "127.0.0.1", []string{"127.0.0.1"}); got != "127.0.0.1" {
		t.Fatal("loopback fixture", got)
	}
	if setupDialAddress("10.0.0.3", "203.0.113.10", []string{"10.0.0.2"}) != "" {
		t.Fatal("unobserved listener ready")
	}
	if setupDialAddress("0.0.0.0", "example.invalid", []string{"10.0.0.2"}) != "" {
		t.Fatal("hostname silently pinned to arbitrary private interface")
	}
}
