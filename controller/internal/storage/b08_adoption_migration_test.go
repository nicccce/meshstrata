package storage

import (
	"context"
	"database/sql"
	"path/filepath"
	"strings"
	"testing"
	"testing/fstest"

	"github.com/nicccce/meshstrata/controller/internal/storage/dbgen"
)

func TestB08AdoptionUpgradePreservesActiveEntry(t *testing.T) {
	ctx := context.Background()
	db, err := sql.Open("sqlite", filepath.Join(t.TempDir(), "upgrade.db"))
	if err != nil {
		t.Fatal(err)
	}
	defer db.Close()
	db.SetMaxOpenConns(1)
	exec := func(query string, args ...any) {
		t.Helper()
		if _, err := db.ExecContext(ctx, query, args...); err != nil {
			t.Fatal(err)
		}
	}
	exec("PRAGMA foreign_keys=ON")
	old := fstest.MapFS{}
	list, err := listMigrations(migrations)
	if err != nil {
		t.Fatal(err)
	}
	for _, item := range list {
		if item.version > 15 {
			break
		}
		data, err := migrations.ReadFile(item.name)
		if err != nil {
			t.Fatal(err)
		}
		old[item.name] = &fstest.MapFile{Data: data}
	}
	if err := migrate(ctx, db, old); err != nil {
		t.Fatal(err)
	}
	hash := strings.Repeat("a", 64)
	exec("INSERT INTO nodes(id,name,connection_mode,role,control_address,updated_at) VALUES ('node','node','direct','node','localhost','now')")
	exec("INSERT INTO node_dns_revisions(node_id,revision,outbound,digest) VALUES ('node',1,'DIRECT',?)", hash)
	exec("INSERT INTO credentials(id,purpose,key_id,ciphertext,created_at) VALUES ('proxy','proxy_entry','key',x'01','now')")
	exec(`INSERT INTO listeners(id,node_id,name,revision,protocol,listen_address,listen_port,outer_transport,credential_ref,config_digest,dns_revision,updated_at)
		VALUES ('old_listener','node','old',1,'vless','127.0.0.1',24001,'tcp','proxy',?,1,'now'),
		       ('candidate_listener','node','candidate',1,'vless','127.0.0.1',24002,'tcp','proxy',?,1,'now')`, hash, hash)
	exec("INSERT INTO routes(id,name,revision,updated_at) VALUES ('route','route',1,'now')")
	exec("INSERT INTO rule_profiles(id,name,revision,updated_at) VALUES ('profile','profile',1,'now')")
	exec("INSERT INTO rule_profile_revisions(profile_id,revision,fallback_target,source_text) VALUES ('profile',1,'REJECT','MATCH,REJECT')")
	exec("INSERT INTO subscriptions(id,name,revision,profile_id,profile_revision,expires_at,token_version,updated_at) VALUES ('sub','sub',3,'profile',1,'later',2,'now')")
	exec("INSERT INTO subscription_download_credentials(id,subscription_id,token_version,key_id,ciphertext) VALUES ('download','sub',2,'key',x'31')")
	exec("UPDATE subscriptions SET download_token_credential_ref='download',download_token_hash=zeroblob(32) WHERE id='sub'")
	exec("INSERT INTO subscription_entries(id,subscription_id,route_id,position,listener_id,expires_at) VALUES ('old_entry','sub','route',0,'old_listener','later')")
	exec("INSERT INTO entry_identities(id,entry_id,generation,credential_ref,expires_at) VALUES ('identity','old_entry',1,'proxy','later')")
	if err := migrate(ctx, db, migrations); err != nil {
		t.Fatal(err)
	}
	q := dbgen.New(db)
	byRoute := dbgen.B08LegacyEntryByRouteParams{SubscriptionID: "sub", RouteID: "route"}
	if err := q.B08InsertStagedEntry(ctx, dbgen.B08InsertStagedEntryParams{ID: "candidate", SubscriptionID: "sub", RouteID: "route",
		Position: 1, ListenerID: "candidate_listener", ExpiresAt: "later", RevocationEpoch: 1}); err != nil {
		t.Fatal(err)
	}
	active, err := q.B08LegacyEntryByRoute(ctx, byRoute)
	if err != nil || active.ID != "old_entry" || active.ListenerID != "old_listener" || active.Staged != 0 {
		t.Fatalf("old entry is no longer active: %+v, %v", active, err)
	}
	identity, err := q.B08Identity(ctx, "identity")
	if err != nil || identity.EntryID != "old_entry" || identity.RevokedAt.Valid {
		t.Fatal("old identity changed", err)
	}
	link, err := q.B08TokenBySubscription(ctx, "sub")
	if err != nil || link.ID != "download" || link.TokenVersion != 2 {
		t.Fatal("old download credential changed", err)
	}
	promote := dbgen.B08PromoteStagedEntryParams{ID: "candidate", SubscriptionID: "sub"}
	if _, err := q.B08PromoteStagedEntry(ctx, promote); err == nil {
		t.Fatal("promotion created two active entries for the same route")
	}
	if err := migrate(ctx, db, migrations); err != nil {
		t.Fatal("restart migration", err)
	}
}
