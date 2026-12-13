package controller

import (
	"bytes"
	"context"
	"crypto/sha256"
	"database/sql"
	"encoding/hex"
	"encoding/json"
	"errors"
	"net/http"
	"net/http/httptest"
	"net/netip"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/nicccce/meshstrata/controller/internal/secrets"
	"github.com/nicccce/meshstrata/controller/internal/storage"
	"github.com/nicccce/meshstrata/controller/internal/storage/dbgen"
	"github.com/nicccce/meshstrata/internal/control"
	"github.com/nicccce/meshstrata/internal/domain"
	"github.com/nicccce/meshstrata/internal/secretstore"
)

func TestInstallTicketSingleUse(t *testing.T) {
	s := nodeInstaller{tickets: make(map[[32]byte]installTicket)}
	ticket := installTicket{node: "node_11111111111111111111111111111111", endpoint: netip.MustParseAddrPort("192.0.2.1:8443"), expires: time.Now().Add(time.Minute)}
	code := strings.Repeat("a", 64)
	if !s.put(code, ticket) {
		t.Fatal("store ticket")
	}
	if got := s.tickets[sha256.Sum256([]byte(code))]; got != ticket {
		t.Fatal("ticket is missing from hashed index")
	}
	var requests sync.WaitGroup
	successful := make(chan installTicket, 32)
	for range cap(successful) {
		requests.Go(func() {
			if got, ok := s.take([]byte(code)); ok {
				successful <- got
			}
		})
	}
	requests.Wait()
	if len(successful) != 1 || <-successful != ticket {
		t.Fatal("concurrent retrieval did not return the original ticket exactly once")
	}
	if _, ok := s.take([]byte(code)); ok {
		t.Fatal("ticket replay accepted")
	}
}

func TestInstallTicketExpiryAndReplacement(t *testing.T) {
	s := nodeInstaller{tickets: make(map[[32]byte]installTicket)}
	ticket := installTicket{node: "node_11111111111111111111111111111111", expires: time.Now().Add(time.Minute)}
	oldCode, newCode, otherCode := strings.Repeat("a", 64), strings.Repeat("b", 64), strings.Repeat("c", 64)
	other := ticket
	other.node = "node_22222222222222222222222222222222"
	if !s.put(oldCode, ticket) || !s.put(otherCode, other) || !s.put(newCode, ticket) {
		t.Fatal("store ticket")
	}
	if _, ok := s.take([]byte(oldCode)); ok {
		t.Fatal("replaced ticket accepted")
	}
	expired := ticket
	expired.expires = time.Now().Add(-time.Minute)
	if s.put(oldCode, expired) {
		t.Fatal("issued expired ticket")
	}
	for _, code := range []string{newCode, otherCode} {
		if _, ok := s.take([]byte(code)); !ok {
			t.Fatal("a valid ticket was invalidated")
		}
	}
	s.tickets[sha256.Sum256([]byte(oldCode))] = expired
	if _, ok := s.take([]byte(oldCode)); ok || len(s.tickets) != 0 {
		t.Fatal("expired redemption did not discard ticket")
	}
}

func TestInstallTicketBinding(t *testing.T) {
	ctx := context.Background()
	for _, state := range []string{"valid", "wrong node", "wrong plan", "replaced plan", "expired plan", "expired token", "rotated token", "revoked token", "consumed token", "existing report", "node revision"} {
		t.Run(state, func(t *testing.T) {
			s, plan := installFixture(t)
			now := time.Now().UTC()
			plain := strings.Repeat("A", 43)
			plan.ExpiresAt = now.Add(2 * time.Minute)
			tokenExpiry := now.Add(time.Minute)
			if state == "expired plan" {
				plan.ExpiresAt = now.Add(-time.Minute)
			}
			if state == "expired token" {
				tokenExpiry = now.Add(-time.Minute)
			}
			writeInstallPlan(t, s, plan)
			tokenID := writeInstallToken(t, s, plan.NodeID, 1, plain, tokenExpiry)
			ticket := installTicket{node: plan.NodeID, plan: plan.Plan, expires: now.Add(5 * time.Minute)}
			if state == "wrong node" {
				ticket.node = "node_22222222222222222222222222222222"
			}
			if state == "wrong plan" {
				ticket.plan.Digest = strings.Repeat("b", 64)
			}
			input, err := s.input(ctx, &ticket)
			switch state {
			case "wrong node", "wrong plan", "expired plan", "expired token":
				if !errors.Is(err, control.ErrSetup) || input != nil {
					t.Fatal("invalid issuance produced setup input", err)
				}
				return
			}
			if err != nil || ticket.token != tokenID || !ticket.expires.Equal(tokenExpiry) {
				t.Fatal("valid input or limited ticket lifetime missing", err)
			}
			var decoded struct {
				Contract string            `json:"contract"`
				Plan     control.SetupPlan `json:"plan"`
				Token    string            `json:"enrollment_token"`
			}
			if err = json.Unmarshal(input, &decoded); err != nil || decoded.Contract != control.SetupContract || decoded.Plan.Plan != plan.Plan || decoded.Plan.NodeID != plan.NodeID || decoded.Token != plain {
				t.Fatal("setup input differs from the approved plan and enrollment")
			}
			if state == "valid" {
				redeemed, err := s.input(ctx, &ticket)
				if err != nil || !bytes.Equal(redeemed, input) {
					t.Fatal("redeemed input differs from issuance", err)
				}
				return
			}
			if state == "replaced plan" {
				plan.Plan.ID = "setup_22222222222222222222222222222222"
				writeInstallPlan(t, s, plan)
			}
			if state == "rotated token" {
				writeInstallToken(t, s, plan.NodeID, 2, strings.Repeat("B", 43), tokenExpiry)
			}
			if err := s.db.Write(ctx, func(q *dbgen.Queries) error {
				switch state {
				case "revoked token":
					return q.B02RevokeTokens(ctx, dbgen.B02RevokeTokensParams{NodeID: string(plan.NodeID), RevokedAt: sql.NullString{String: now.Format(time.RFC3339Nano), Valid: true}})
				case "consumed token":
					_, err := q.B02ConsumeToken(ctx, dbgen.B02ConsumeTokenParams{ID: tokenID, ExpiresAt: now.Format(time.RFC3339Nano), CsrHash: sql.NullString{String: strings.Repeat("a", 64), Valid: true}, Certificate: []byte("fixture")})
					return err
				case "existing report":
					return q.SetupPutReport(ctx, dbgen.SetupPutReportParams{PlanID: string(plan.Plan.ID), NodeID: string(plan.NodeID), ReportID: "report_11111111111111111111111111111111", Digest: plan.Plan.Digest, Report: []byte("{}")})
				case "node revision":
					_, err := q.B02BumpNode(ctx, dbgen.B02BumpNodeParams{ID: string(plan.NodeID), Revision: 1, UpdatedAt: now.Format(time.RFC3339Nano)})
					return err
				default:
					return nil
				}
			}); err != nil {
				t.Fatal(err)
			}
			code := strings.Repeat("a", 64)
			if !s.put(code, ticket) {
				t.Fatal("store ticket")
			}
			for _, query := range []string{"?unexpected=1", "", ""} {
				w := httptest.NewRecorder()
				s.redeem(w, httptest.NewRequest(http.MethodPost, "/api/v1/node-install"+query, strings.NewReader(code)))
				if w.Code != http.StatusNotFound || w.Header().Get("Cache-Control") != "no-store" || w.Header().Get("Referrer-Policy") != "no-referrer" || strings.Contains(w.Body.String(), plain) || strings.Contains(w.Body.String(), code) {
					t.Fatal("stale redemption disclosed installer data", w.Code)
				}
				if got := len(s.tickets); (query != "" && got != 1) || (query == "" && got != 0) {
					t.Fatal("invalid query consumed the ticket or stale redemption retained it")
				}
			}
		})
	}
}

func installFixture(t *testing.T) (*nodeInstaller, control.SetupPlan) {
	t.Helper()
	ctx := context.Background()
	db, err := storage.Open(ctx, t.TempDir())
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { db.Close() })
	cipher, err := secrets.New(secrets.Options{CurrentKeyID: "test", Keys: map[string][]byte{"test": bytes.Repeat([]byte{1}, 32)}})
	if err != nil {
		t.Fatal(err)
	}
	plan := control.SetupPlan{
		Contract: control.SetupContract, NodeID: "node_11111111111111111111111111111111", NodeRevision: 1,
		Plan: control.Pin{ID: "setup_11111111111111111111111111111111", Revision: 2},
		Choices: control.SetupChoices{
			Protocol: domain.VLESS, ListenAddress: "0.0.0.0", PoolFirst: 19000, PoolLast: 19002, AdvertiseHost: "192.0.2.1", RealityDestination: "192.0.2.2:443", ServerNames: []string{"test.example"},
			DNS: control.SetupDNS{Bootstrap: []string{"192.0.2.53"}, Resolvers: []string{"192.0.2.53"}}, Canary: control.SetupCanary{Host: "192.0.2.2", Port: 8080}, AllowedNextNodes: []domain.ID{},
		},
	}
	plan.Plan.Digest, err = control.ComponentDigest(plan.Choices)
	if err != nil {
		t.Fatal(err)
	}
	if err = db.Write(ctx, func(q *dbgen.Queries) error {
		return q.CreateNode(ctx, dbgen.CreateNodeParams{ID: string(plan.NodeID), Name: "fixture", ConnectionMode: "direct", Role: "node", ControlAddress: "192.0.2.1", UpdatedAt: time.Now().UTC().Format(time.RFC3339Nano)})
	}); err != nil {
		t.Fatal(err)
	}
	return &nodeInstaller{db: db, cipher: cipher, tickets: make(map[[32]byte]installTicket)}, plan
}

func writeInstallPlan(t *testing.T, s *nodeInstaller, plan control.SetupPlan) {
	t.Helper()
	raw, err := json.Marshal(plan)
	if err != nil || !plan.Valid() {
		t.Fatal("invalid plan fixture", err)
	}
	ctx := context.Background()
	if err = s.db.Write(ctx, func(q *dbgen.Queries) error {
		return q.SetupPutPlan(ctx, dbgen.SetupPutPlanParams{ID: string(plan.Plan.ID), NodeID: string(plan.NodeID), NodeRevision: int64(plan.NodeRevision), Digest: plan.Plan.Digest, ExpiresAt: plan.ExpiresAt.Format(time.RFC3339Nano), Plan: raw, IdemKey: string(plan.Plan.ID), RequestDigest: plan.Plan.Digest})
	}); err != nil {
		t.Fatal(err)
	}
}

func writeInstallToken(t *testing.T, s *nodeInstaller, node domain.ID, generation int64, plain string, expiry time.Time) string {
	t.Helper()
	ctx := context.Background()
	id, err := domain.NewID("token")
	if err != nil {
		t.Fatal(err)
	}
	sealed, err := s.cipher.Seal(ctx, secretstore.Binding{Ref: id, Purpose: secretstore.Certificate}, []byte(plain))
	if err != nil {
		t.Fatal(err)
	}
	hash := sha256.Sum256([]byte(plain))
	if err = s.db.Write(ctx, func(q *dbgen.Queries) error {
		if err := q.B02InsertCredential(ctx, dbgen.B02InsertCredentialParams{ID: string(id), Purpose: string(secretstore.Certificate), KeyID: sealed.KeyID, Ciphertext: sealed.Ciphertext, CreatedAt: time.Now().UTC().Format(time.RFC3339Nano)}); err != nil {
			return err
		}
		return q.B02InsertToken(ctx, dbgen.B02InsertTokenParams{ID: string(id), NodeID: string(node), Generation: generation, TokenHash: hex.EncodeToString(hash[:]), ExpiresAt: expiry.Format(time.RFC3339Nano)})
	}); err != nil {
		t.Fatal(err)
	}
	return string(id)
}
