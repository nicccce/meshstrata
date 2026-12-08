package business

import (
	"context"
	"database/sql"
	"encoding/json"
	channel "github.com/nicccce/meshstrata/controller/internal/control"
	"github.com/nicccce/meshstrata/controller/internal/stage3"
	"github.com/nicccce/meshstrata/controller/internal/storage/dbgen"
	protocol "github.com/nicccce/meshstrata/internal/control"
	"github.com/nicccce/meshstrata/internal/domain"
	"net/http/httptest"
	"strings"
	"sync/atomic"
	"testing"
	"time"
)

type usageChannelFake struct {
	calls atomic.Int32
	read  func(context.Context, domain.ID, []protocol.UsageIdentity) (protocol.UsageSnapshot, error)
}

func (*usageChannelFake) ObserveV2(context.Context, domain.ID, protocol.ObservationRequestV2) error {
	return nil
}
func (f *usageChannelFake) ReadUsage(ctx context.Context, node domain.ID, entries []protocol.UsageIdentity) (protocol.UsageSnapshot, error) {
	f.calls.Add(1)
	return f.read(ctx, node, entries)
}
func usageTestID(prefix string) domain.ID {
	return domain.ID(prefix + "_11111111111111111111111111111111")
}
func TestUsagePerNodeAggregationPartialUnknownAndNoHistory(t *testing.T) {
	now := time.Now().UTC()
	node := usageTestID("node")
	other := usageTestID("other")
	one := usageScopeEntry{Active: true, Node: node, ID: protocol.UsageIdentity{EntryID: usageTestID("entry"), IdentityID: usageTestID("identity"), Generation: 1}, Route: protocol.Pin{ID: usageTestID("route"), Revision: 1, Digest: strings.Repeat("a", 64)}, Sync: "confirmed", ExpiresAt: now.Add(time.Hour)}
	two := one
	two.ID.EntryID = usageTestID("entrytwo")
	two.ID.IdentityID = usageTestID("identitytwo")
	scope := usageScope{ID: usageTestID("subscription"), Revision: 3, Desired: 2, Active: true, Entries: []usageScopeEntry{one, two}}
	source := &usageChannelFake{}
	source.read = func(_ context.Context, n domain.ID, ids []protocol.UsageIdentity) (protocol.UsageSnapshot, error) {
		if n == other {
			return protocol.UsageSnapshot{}, channel.ErrUsageOffline
		}
		out := protocol.UsageSnapshot{StartedAt: now, FinishedAt: now, Entries: []protocol.UsageEntry{}}
		for _, id := range ids {
			z := protocol.UsageStats{Connections: "1", Uploaded: "9007199254740993", Downloaded: "7", Total: "9007199254741000"}
			out.Entries = append(out.Entries, protocol.UsageEntry{UsageIdentity: id, State: "available", Stats: &z})
		}
		return out, nil
	}
	s := &Service{Channel: source}
	v := s.collectUsage(context.Background(), scope, usageTestID("q"), now)
	if source.calls.Load() != 1 || v.State != "available" || v.Coverage != "complete" || v.Totals == nil || *v.Totals.Uploaded != "18014398509481986" {
		t.Fatal(v, source.calls.Load())
	}
	raw, _ := json.Marshal(v)
	for _, sensitive := range []string{"connections\":[", "inboundName", "password", "destinationIP"} {
		if strings.Contains(string(raw), sensitive) {
			t.Fatal("raw data leak")
		}
	}
	if v.History.Uploaded != nil || v.History.Connections != nil {
		t.Fatal("fake history")
	}
	scope.Entries[1].Node = other
	v = s.collectUsage(context.Background(), scope, usageTestID("q"), now)
	if v.State != "partial" || v.Totals != nil || v.Entries[1].Uploaded != nil || v.Entries[1].Reason != "offline" {
		t.Fatal(v)
	}
	scope.Entries[0].Sync = "pending"
	v = s.collectUsage(context.Background(), scope, usageTestID("q"), now)
	if v.State != "unavailable" || v.Coverage != "none" || v.Entries[0].Connections != nil {
		t.Fatal("unknown zero", v)
	}
	scope.Active = false
	before := source.calls.Load()
	v = s.collectUsage(context.Background(), scope, usageTestID("q"), now)
	if source.calls.Load() != before || v.Entries[0].Reason != "subscription_inactive" {
		t.Fatal("revoked subscription queried")
	}
}
func TestUsageHTTPAuthenticationAndStrictInput(t *testing.T) {
	_, handler := fixture(t)
	path := "/api/v1/subscriptions/" + string(usageTestID("subscription")) + "/usage/query"
	call := func(body string, session, csrf bool) int {
		r := httptest.NewRequest("POST", path, strings.NewReader(body))
		r.Header.Set("Content-Type", "application/json")
		if session {
			r.Header.Set("Test-Session", "yes")
		}
		if csrf {
			r.Header.Set("Origin", "https://admin.test")
			r.Header.Set("X-CSRF-Token", "test")
		}
		w := httptest.NewRecorder()
		handler.ServeHTTP(w, r)
		return w.Code
	}
	valid := `{"request_id":"q_11111111111111111111111111111111"}`
	if call(valid, false, false) != 401 || call(valid, true, false) != 403 {
		t.Fatal("auth/origin/csrf")
	}
	for _, raw := range []string{`{}`, `{"request_id":null}`, `{"request_id":"q_11111111111111111111111111111111","node_id":"node_other"}`, `{"request_id":"q_11111111111111111111111111111111","request_id":"q_11111111111111111111111111111111"}`} {
		if code := call(raw, true, true); code != 400 {
			t.Fatal(raw, code)
		}
	}
	if call(valid, true, true) != 404 {
		t.Fatal("unknown subscription")
	}
}

// Empty reviewed revisions are a deliberately incomplete local fixture. They
// exercise the HTTP receipt/CAS rules and must never be projected as total zero.
func TestUsageHTTPReceiptAndScopeCAS(t *testing.T) {
	s, h := fixture(t)
	ctx := context.Background()
	now := time.Now().UTC()
	sub := usageTestID("subscription")
	profile, _, err := s.Rules.SaveProfile(ctx, domain.Mutation{IdempotencyKey: "usage-profile"}, stage3.ProfileInput{Name: "Usage", Source: "MATCH,All-Proxies"})
	if err != nil {
		t.Fatal(err)
	}
	err = s.DB.Write(ctx, func(q *dbgen.Queries) error {
		if e := q.B08InsertSubscription(ctx, dbgen.B08InsertSubscriptionParams{ID: string(sub), Name: "Usage", ProfileID: string(profile.ID), ProfileRevision: int64(profile.Revision), ExpiresAt: now.Add(time.Hour).Format(time.RFC3339Nano), ClientMode: "tun", UpdatedAt: now.Format(time.RFC3339Nano)}); e != nil {
			return e
		}
		if e := q.B08InsertRevision(ctx, dbgen.B08InsertRevisionParams{SubscriptionID: string(sub), Revision: 1, Digest: strings.Repeat("a", 64), Name: "Usage", ExpiresAt: now.Add(time.Hour).Format(time.RFC3339Nano), ProfileID: string(profile.ID), ProfileRevision: int64(profile.Revision), ProfileDigest: profile.Digest, PreferencesJson: "{}"}); e != nil {
			return e
		}
		return q.B08InsertHead(ctx, dbgen.B08InsertHeadParams{SubscriptionID: string(sub), DesiredRevision: 1})
	})
	if err != nil {
		t.Fatal(err)
	}
	path := "/api/v1/subscriptions/" + string(sub) + "/usage/query"
	id := usageTestID("usageq")
	first := request(t, h, "POST", path, map[string]any{"request_id": id}, 200)
	if string(first["totals"]) != "null" || string(first["state"]) != `"unavailable"` {
		t.Fatal("empty invented zero", first)
	}
	again := request(t, h, "POST", path, map[string]any{"request_id": id}, 200)
	if !reflectJSON(first, again) {
		t.Fatal("replay resampled")
	}
	request(t, h, "POST", path, map[string]any{"request_id": usageTestID("newq")}, 429)
	scope, err := s.usageScope(ctx, sub)
	if err != nil {
		t.Fatal(err)
	}
	other := usageTestID("busyq")
	s.usageMu.Lock()
	s.usageCache[other] = &usageCache{sub: sub, scope: scope.fingerprint(), pending: true, started: now}
	s.usageMu.Unlock()
	request(t, h, "POST", path, map[string]any{"request_id": other}, 409)
	err = s.DB.Write(ctx, func(q *dbgen.Queries) error {
		_, e := q.B08RevokeSubscription(ctx, dbgen.B08RevokeSubscriptionParams{ID: string(sub), Expected: 1, At: sql.NullString{String: now.Format(time.RFC3339Nano), Valid: true}})
		return e
	})
	if err != nil {
		t.Fatal(err)
	}
	request(t, h, "POST", path, map[string]any{"request_id": id}, 409)
}
