package business

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"net/http"
	"testing"
	"time"

	"github.com/nicccce/meshstrata/controller/internal/egress"
	"github.com/nicccce/meshstrata/controller/internal/stage3"
	"github.com/nicccce/meshstrata/controller/internal/storage/dbgen"
	"github.com/nicccce/meshstrata/internal/control"
	"github.com/nicccce/meshstrata/internal/domain"
)

func defaultFixture(t *testing.T) (*Service, http.Handler, domain.ID, control.Pin) {
	t.Helper()
	s, h := fixture(t)
	ctx := context.Background()
	must := func(err error) {
		t.Helper()
		if err != nil {
			t.Fatal(err)
		}
	}
	node, err := domain.NewID("node")
	must(err)
	dnsID, err := domain.NewID("dns")
	must(err)
	dns := control.DNSInput{Bootstrap: []string{"127.0.0.1"}, Resolvers: []string{"127.0.0.1"}}
	dns.Pin, err = stage3.NewPin(dnsID, 1, control.DNSPolicy{Bootstrap: dns.Bootstrap, Resolvers: dns.Resolvers})
	must(err)
	data, err := json.Marshal(dns)
	must(err)
	now := time.Now().UTC().Format(time.RFC3339Nano)
	must(s.DB.Write(ctx, func(q *dbgen.Queries) error {
		if err := q.CreateNode(ctx, dbgen.CreateNodeParams{ID: string(node), Name: "default", ConnectionMode: "direct", Role: "node", ControlAddress: "localhost", UpdatedAt: now}); err != nil {
			return err
		}
		if _, err := q.I03CPrepareNode(ctx, dbgen.I03CPrepareNodeParams{ID: string(node), Revision: 1, TargetDnsRevision: 1, UpdatedAt: now}); err != nil {
			return err
		}
		return q.I03CPutPreparation(ctx, dbgen.I03CPutPreparationParams{NodeID: string(node), Revision: 2, Digest: dns.Pin.Digest, Dns: data, Sockets: []byte("[]")})
	}))
	s.Egress, err = egress.NewService(stage3.EgressOptions{Runtime: stage3.Runtime{DB: s.DB}, Cipher: &admissionCipher{}})
	must(err)
	return s, h, node, dns.Pin
}

func TestDefaultEgressHTTPReuseAndArchive(t *testing.T) {
	s, h, node, dns := defaultFixture(t)
	ctx := context.Background()
	call := func(key string, pin control.Pin, status int) control.Pin {
		t.Helper()
		body := map[string]any{"idempotency_key": key, "expected_revision": 0, "node_id": node, "dns": pin}
		out := request(t, h, "POST", "/api/v1/egress-policies/default", body, status)
		var result control.Pin
		if status == 202 && (json.Unmarshal(out["pin"], &result) != nil || !result.Valid()) {
			t.Fatal("missing policy")
		}
		return result
	}
	stale := dns
	stale.Revision++
	call("bad", stale, 409)
	target := control.EgressTarget{NodeID: node, Type: "node_default"}
	pin, err := s.Egress.SaveTarget(ctx, domain.Mutation{IdempotencyKey: "manual"}, stage3.EgressTargetInput{Name: "existing", Spec: target})
	if err != nil {
		t.Fatal(err)
	}
	policy, err := s.Egress.SavePolicy(ctx, domain.Mutation{IdempotencyKey: "manual"}, stage3.EgressDraft{Name: "existing", Spec: control.EgressSpec{NodeID: node, DNS: dns, Targets: []control.PinnedEgressTarget{{Pin: pin, Spec: target}}, Rules: []control.EgressRule{{Destination: "MATCH", Target: &pin}}}})
	if err != nil {
		t.Fatal(err)
	}
	if call("first", dns, 202) != policy || call("second", dns, 202) != policy {
		t.Fatal("did not reuse manual policy")
	}
	call("second", stale, 409)
	if err := s.DB.Write(ctx, func(q *dbgen.Queries) error {
		return q.I03CArchive(ctx, dbgen.I03CArchiveParams{Kind: "policy", ID: string(policy.ID), Revision: 1, ArchivedAt: time.Now().UTC().Format(time.RFC3339Nano)})
	}); err != nil {
		t.Fatal(err)
	}
	replacement := call("third", dns, 202)
	if replacement == policy || call("first", dns, 202) != policy {
		t.Fatal("archive or idempotency failure")
	}
	spec, err := s.Egress.Policy(ctx, replacement)
	if err != nil || len(spec.Targets) != 1 || spec.Targets[0].Pin != pin {
		t.Fatal("did not reuse existing target", err)
	}
	newTarget, err := s.Egress.SaveTarget(ctx, domain.Mutation{IdempotencyKey: "edited", ExpectedRevision: pin.Revision}, stage3.EgressTargetInput{ID: pin.ID, Name: "renamed", Spec: target})
	if err != nil {
		t.Fatal(err)
	}
	spec, err = s.Egress.Policy(ctx, call("fourth", dns, 202))
	if err != nil || len(spec.Targets) != 1 || spec.Targets[0].Pin != newTarget {
		t.Fatal("stale target pin reused", err)
	}
}

func TestDefaultEgressAtomicAndConcurrent(t *testing.T) {
	s, _, node, dns := defaultFixture(t)
	ctx := context.Background()
	failing, err := egress.NewService(stage3.EgressOptions{Runtime: stage3.Runtime{DB: s.DB, NewID: func(kind string) (domain.ID, error) {
		if kind == "policy" {
			return "", errors.New("test failure")
		}
		return domain.NewID(kind)
	}}, Cipher: &admissionCipher{}})
	if err != nil {
		t.Fatal(err)
	}
	if _, err := failing.EnsureDefault(ctx, domain.Mutation{IdempotencyKey: "fail"}, node, dns); err == nil {
		t.Fatal("unexpected success")
	}
	check := func(kind string, count int) {
		t.Helper()
		err := s.DB.Read(ctx, func(q *dbgen.Queries) error {
			rows, err := q.I03CListEgress(ctx, dbgen.I03CListEgressParams{Kind: kind, NodeID: string(node), PageSize: 200})
			if err != nil {
				return err
			}
			if len(rows) != count {
				return fmt.Errorf("%s count %d, want %d", kind, len(rows), count)
			}
			return nil
		})
		if err != nil {
			t.Fatal(err)
		}
	}
	check("target", 0)
	results := make(chan control.Pin, 8)
	for i := 0; i < cap(results); i++ {
		go func(key string) {
			pin, err := s.Egress.EnsureDefault(ctx, domain.Mutation{IdempotencyKey: key}, node, dns)
			if err != nil {
				t.Error(err)
			}
			results <- pin
		}(fmt.Sprint(i))
	}
	first := <-results
	for i := 1; i < cap(results); i++ {
		if p := <-results; !p.Valid() || p != first {
			t.Error("concurrent results disagree")
		}
	}
	check("target", 1)
	check("policy", 1)
}
