package enrollment

import (
	"bytes"
	"context"
	"encoding/json"
	"net/http/httptest"
	"reflect"
	"strings"
	"sync"
	"testing"

	"github.com/nicccce/meshstrata/controller/internal/storage"
	"github.com/nicccce/meshstrata/internal/domain"
)

func metadataHTTP(t *testing.T, f *fixture, id domain.ID, in MetadataInput, status int) NodeMetadata {
	t.Helper()
	raw, _ := json.Marshal(in)
	r := httptest.NewRequest("PATCH", "/api/v1/nodes/"+string(id)+"/metadata", bytes.NewReader(raw))
	r.Header.Set("Content-Type", "application/json")
	w := httptest.NewRecorder()
	f.s.ManagementHandler().ServeHTTP(w, r)
	if w.Code != status {
		t.Fatalf("metadata HTTP status %d want %d: %s", w.Code, status, w.Body.String())
	}
	var out NodeMetadata
	if status == 200 && json.Unmarshal(w.Body.Bytes(), &out) != nil {
		t.Fatal("metadata DTO")
	}
	return out
}
func TestMetadataCASReplayRollbackAndIdentity(t *testing.T) {
	f := setup(t)
	ctx := context.Background()
	m := issue(t, f, "metadata")
	_, csrPEM := csr(t)
	identity, e := f.s.Enroll(ctx, m.Token, csrPEM)
	if e != nil {
		t.Fatal(e)
	}
	cert := certificate(t, identity)
	identityChanges := f.removed.Load()
	before, _ := f.s.Get(ctx, m.NodeID)
	initial, e := f.s.Metadata(ctx, m.NodeID)
	if e != nil || initial.Revision != 1 || initial.Regulation != "unknown" || initial.ManualLocation || initial.Tags == nil {
		t.Fatal("legacy defaults", initial, e)
	}
	input := MetadataInput{Mutation: domain.Mutation{ExpectedRevision: 1, IdempotencyKey: "meta-save"}, Country: " 中国 ", City: "上海", Regulation: "strong_regulation", Tags: []string{"生产", "边缘"}}
	saved := metadataHTTP(t, f, m.NodeID, input, 200)
	if saved.Revision != 2 || saved.Country != "中国" || !saved.ManualLocation || saved.NodeRevision != before.Revision {
		t.Fatal("save", saved)
	}
	metadataHTTP(t, f, m.NodeID, input, 200)
	changed := input
	changed.City = "北京"
	metadataHTTP(t, f, m.NodeID, changed, 409)
	changed.IdempotencyKey = "stale"
	metadataHTTP(t, f, m.NodeID, changed, 409)
	f.db.fail.Store(true)
	changed.ExpectedRevision = 2
	changed.IdempotencyKey = "rollback"
	metadataHTTP(t, f, m.NodeID, changed, 500)
	f.db.fail.Store(false)
	current, _ := f.s.Metadata(ctx, m.NodeID)
	if !reflect.DeepEqual(current, saved) {
		t.Fatal("partial metadata transaction")
	}
	var wg sync.WaitGroup
	results := make(chan error, 2)
	for _, name := range []string{"race-a", "race-b"} {
		wg.Add(1)
		go func(key string) {
			defer wg.Done()
			in := changed
			in.IdempotencyKey = key
			in.Tags = append([]string{}, changed.Tags...)
			_, e := f.s.UpdateMetadata(ctx, m.NodeID, in)
			results <- e
		}(name)
	}
	wg.Wait()
	close(results)
	success, conflicts := 0, 0
	for e := range results {
		if e == nil {
			success++
		} else {
			code(t, e, domain.RevisionConflict)
			conflicts++
		}
	}
	if success != 1 || conflicts != 1 {
		t.Fatal("CAS race")
	}
	after, _ := f.s.Get(ctx, m.NodeID)
	if !reflect.DeepEqual(before, after) || f.removed.Load() != identityChanges {
		t.Fatal("display edit changed runtime/identity DTO")
	}
	authenticated, e := f.s.Authenticate(ctx, cert)
	if e != nil || authenticated != m.NodeID {
		t.Fatal("metadata invalidated existing management certificate", e)
	}
	missing := httptest.NewRequest("PATCH", "/api/v1/nodes/"+string(m.NodeID)+"/metadata", strings.NewReader(`{"expected_revision":1,"idempotency_key":"missing-fields","regulation":"unknown","tags":[]}`))
	missing.Header.Set("Content-Type", "application/json")
	response := httptest.NewRecorder()
	f.s.ManagementHandler().ServeHTTP(response, missing)
	if response.Code != 400 {
		t.Fatal("missing fields silently clear location")
	}
	f.guard.deny = true
	metadataHTTP(t, f, m.NodeID, changed, 401)
	f.guard.deny = false
	for _, in := range []MetadataInput{
		{Mutation: input.Mutation, Country: strings.Repeat("中", 81), Regulation: "unknown", Tags: []string{}},
		{Mutation: input.Mutation, City: "bad\ncity", Regulation: "unknown", Tags: []string{}},
		{Mutation: input.Mutation, Regulation: "country-derived", Tags: []string{}},
		{Mutation: input.Mutation, Regulation: "unknown", Tags: []string{"same", "same"}},
		{Mutation: input.Mutation, Regulation: "unknown", Tags: []string{strings.Repeat("a", 33)}},
	} {
		metadataHTTP(t, f, m.NodeID, in, 400)
	}
}
func TestMetadataPersistsAfterStoreReopen(t *testing.T) {
	ctx := context.Background()
	dir := t.TempDir()
	f := setup(t)
	store, e := storage.Open(ctx, dir)
	if e != nil {
		t.Fatal(e)
	}
	svc, e := New(NewRepository(store), f.cipher, f.guard, f.s.options)
	if e != nil {
		t.Fatal(e)
	}
	m, e := svc.Issue(ctx, "", IssueRequest{ExpectedRevision: 0, IdempotencyKey: "persist", Name: "node", Mode: "direct", Role: "node", ControlAddress: "127.0.0.1", ProxyAddress: "127.0.0.1"})
	if e != nil {
		t.Fatal(e)
	}
	in := MetadataInput{Mutation: domain.Mutation{ExpectedRevision: 1, IdempotencyKey: "save"}, Country: "日本", City: "東京", Regulation: "weak_regulation", Tags: []string{"出口"}}
	saved, e := svc.UpdateMetadata(ctx, m.NodeID, in)
	if e != nil {
		t.Fatal(e)
	}
	store.Close()
	store, e = storage.Open(ctx, dir)
	if e != nil {
		t.Fatal(e)
	}
	defer store.Close()
	svc, e = New(NewRepository(store), f.cipher, f.guard, f.s.options)
	if e != nil {
		t.Fatal(e)
	}
	got, e := svc.Metadata(ctx, m.NodeID)
	if e != nil || !reflect.DeepEqual(saved, got) {
		t.Fatal("metadata lost after reopen", e)
	}
	in.ExpectedRevision = got.Revision
	in.IdempotencyKey = "clear"
	in.Country = ""
	in.City = ""
	in.Tags = []string{}
	cleared, e := svc.UpdateMetadata(ctx, m.NodeID, in)
	if e != nil || !cleared.ManualLocation || cleared.Country != "" || len(cleared.Tags) != 0 {
		t.Fatal("manual clear", e)
	}
}

func TestDisplayRenameViaMetadataPreservesRuntimeRevisionAndLocation(t *testing.T) {
	f := setup(t)
	ctx := context.Background()
	m := issue(t, f, "display-rename")
	before, e := f.s.Get(ctx, m.NodeID)
	if e != nil {
		t.Fatal(e)
	}
	send := func(body string, want int) NodeMetadata {
		t.Helper()
		r := httptest.NewRequest("PATCH", "/api/v1/nodes/"+string(m.NodeID)+"/metadata", strings.NewReader(body))
		r.Header.Set("Content-Type", "application/json")
		w := httptest.NewRecorder()
		f.s.ManagementHandler().ServeHTTP(w, r)
		if w.Code != want {
			t.Fatalf("status %d want %d: %s", w.Code, want, w.Body.String())
		}
		var out NodeMetadata
		if want == 200 && json.Unmarshal(w.Body.Bytes(), &out) != nil {
			t.Fatal("decode metadata")
		}
		return out
	}
	renamed := send(`{"expected_revision":1,"idempotency_key":"rename-1","name":"  香港-CN2  "}`, 200)
	if renamed.Revision != 2 || renamed.NodeRevision != before.Revision || renamed.ManualLocation {
		t.Fatalf("unexpected metadata after rename: %+v", renamed)
	}
	node, e := f.s.Get(ctx, m.NodeID)
	if e != nil || node.Name != "香港-CN2" || node.Revision != before.Revision {
		t.Fatalf("node after display rename: %+v, err=%v", node, e)
	}
	// Exact idempotent replay succeeds without bumping revision.
	replayed := send(`{"expected_revision":1,"idempotency_key":"rename-1","name":"  香港-CN2  "}`, 200)
	if replayed.Revision != 2 {
		t.Fatalf("replay bumped revision: %+v", replayed)
	}
	// Stale revision or blank name rejected.
	send(`{"expected_revision":1,"idempotency_key":"rename-stale","name":"Other"}`, 409)
	send(`{"expected_revision":2,"idempotency_key":"rename-blank","name":"   "}`, 400)
}
