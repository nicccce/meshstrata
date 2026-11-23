package business

import (
	"context"
	"crypto/rand"
	"encoding/json"
	"errors"
	"strings"
	"testing"
	"time"

	"github.com/nicccce/meshstrata/controller/internal/egress"
	"github.com/nicccce/meshstrata/controller/internal/secrets"
	"github.com/nicccce/meshstrata/controller/internal/stage3"
	"github.com/nicccce/meshstrata/controller/internal/storage/dbgen"
	"github.com/nicccce/meshstrata/internal/control"
	"github.com/nicccce/meshstrata/internal/domain"
	"github.com/nicccce/meshstrata/internal/secretstore"
)

type admissionCipher struct {
	secretstore.Cipher
	opens int
}

func (c *admissionCipher) Open(ctx context.Context, b secretstore.Binding, v secretstore.Sealed) ([]byte, error) {
	c.opens++
	return c.Cipher.Open(ctx, b, v)
}

type admissionChannel struct {
	calls   int
	request control.ObservationRequestV2
}

func (c *admissionChannel) ObserveV2(_ context.Context, _ domain.ID, r control.ObservationRequestV2) error {
	if !r.Valid() {
		return errors.New("invalid observation request")
	}
	c.calls++
	c.request = r
	return nil
}

func TestEgressValidationWaitsForCurrentInventory(t *testing.T) {
	for _, mode := range []string{"missing", "old-revision", "expired", "wrong-dns"} {
		t.Run(mode, func(t *testing.T) {
			s, handler := fixture(t)
			ctx := context.Background()
			now := time.Now().UTC()
			must := func(err error) {
				t.Helper()
				if err != nil {
					t.Fatal(err)
				}
			}
			id := func(kind string) domain.ID { v, err := domain.NewID(kind); must(err); return v }
			node := id("node")
			dns := control.DNSInput{Bootstrap: []string{"127.0.0.1"}, Resolvers: []string{"127.0.0.1"}}
			var err error
			dns.Pin, err = stage3.NewPin(id("dns"), 1, control.DNSPolicy{Bootstrap: dns.Bootstrap, Resolvers: dns.Resolvers})
			must(err)
			spec := control.SocketSpec{Address: "127.0.0.1", RequestedPort: 30000, Transport: "tcp", ServerNames: []string{}, ShortIDs: []string{}}
			socketPin, err := stage3.NewPin(id("socket"), 1, spec)
			must(err)
			sockets := []control.PinnedSocketSpecV2{{Protocol: domain.SS2022, Pin: socketPin, Spec: spec, PoolFirst: 30000, PoolLast: 30009}}
			dnsJSON, err := json.Marshal(dns)
			must(err)
			socketJSON, err := json.Marshal(sockets)
			must(err)
			must(s.DB.Write(ctx, func(q *dbgen.Queries) error {
				if err := q.CreateNode(ctx, dbgen.CreateNodeParams{ID: string(node), Name: "admission", ConnectionMode: "direct", Role: "node", ControlAddress: "localhost", UpdatedAt: now.Format(time.RFC3339Nano)}); err != nil {
					return err
				}
				rows, err := q.I03CPrepareNode(ctx, dbgen.I03CPrepareNodeParams{ID: string(node), Revision: 1, TargetDnsRevision: 1, UpdatedAt: now.Format(time.RFC3339Nano)})
				if err != nil {
					return err
				}
				if rows != 1 {
					return errors.New("preparation CAS failed")
				}
				return q.I03CPutPreparation(ctx, dbgen.I03CPutPreparationParams{NodeID: string(node), Revision: 2, Digest: strings.Repeat("a", 64), Dns: dnsJSON, Sockets: socketJSON})
			}))
			key := make([]byte, 32)
			_, err = rand.Read(key)
			must(err)
			cipher, err := secrets.New(secrets.Options{CurrentKeyID: "admission", Keys: map[string][]byte{"admission": key}})
			clear(key)
			must(err)
			counter := &admissionCipher{Cipher: cipher}
			s.Cipher = counter
			s.Egress, err = egress.NewService(stage3.EgressOptions{Runtime: stage3.Runtime{DB: s.DB, Now: time.Now, NewID: domain.NewID}, Cipher: counter})
			must(err)
			target := control.EgressTarget{NodeID: node, Type: "socks5", Host: "203.0.113.10", DialIP: "203.0.113.10", Port: 1080}
			pin, err := s.Egress.SaveTarget(ctx, domain.Mutation{IdempotencyKey: "target"}, stage3.EgressTargetInput{Name: "admission", Spec: target})
			must(err)
			pin, err = s.Egress.ReplaceTargetAuth(ctx, domain.Mutation{ExpectedRevision: pin.Revision, IdempotencyKey: "credentials"}, pin, stage3.ProxyAuth{Username: "fixture-user", Password: "fixture-password-16"})
			must(err)
			sender := &admissionChannel{}
			s.Channel = sender
			counter.opens = 0
			inventory := dbgen.I03PutInventoryParams{NodeID: string(node), NodeRevision: 2, DnsDigest: dns.Pin.Digest, Dns: dnsJSON, Loops: []byte(`{}`), ObservedAt: now.Format("2006-01-02T15:04:05.000000000Z"), ExpiresAt: now.Add(time.Minute).Format("2006-01-02T15:04:05.000000000Z")}
			bad := inventory
			switch mode {
			case "old-revision":
				bad.NodeRevision = 1
			case "expired":
				bad.ExpiresAt = now.Add(-time.Second).Format("2006-01-02T15:04:05.000000000Z")
			case "wrong-dns":
				bad.DnsDigest = strings.Repeat("b", 64)
			}
			if mode != "missing" {
				must(s.DB.Write(ctx, func(q *dbgen.Queries) error { return q.I03PutInventory(ctx, bad) }))
			}
			body := map[string]any{"expected_revision": pin.Revision, "idempotency_key": "validate-before-refresh", "pin": pin}
			out := request(t, handler, "POST", "/api/v1/egress-targets/"+string(pin.ID)+"/validate", body, 409)
			var problem domain.Problem
			must(json.Unmarshal(out["error"], &problem))
			if problem.Code != "OBSERVATION_UNAVAILABLE" {
				t.Fatal("wrong inventory admission code")
			}
			if sender.calls != 0 || counter.opens != 0 {
				t.Fatal("stale inventory reached secret access or observation delivery")
			}
			must(s.DB.Write(ctx, func(q *dbgen.Queries) error { return q.I03PutInventory(ctx, inventory) }))
			body["idempotency_key"] = "validate-after-refresh"
			out = request(t, handler, "POST", "/api/v1/egress-targets/"+string(pin.ID)+"/validate", body, 202)
			if sender.calls != 1 || counter.opens != 1 || sender.request.Target == nil || *sender.request.Target != pin || sender.request.Preparation == nil || sender.request.Preparation.NodeRevision != 2 || sender.request.Preparation.DNS.Pin != dns.Pin {
				t.Fatal("current inventory did not deliver exact bound target")
			}
			if sender.request.Preparation.Target == nil || sender.request.Preparation.Target.Auth == nil {
				t.Fatal("current request missing private auth")
			}
			raw, _ := json.Marshal(out)
			if strings.Contains(string(raw), "fixture-password-16") {
				t.Fatal("validation response leaked auth")
			}
		})
	}
}
