package storage

import (
	"context"
	"database/sql"
	"strings"
	"testing"
	"testing/fstest"
)

func TestUpgradeProtocolsPreservesBindings(t *testing.T) {
	ctx := context.Background()
	db, err := sql.Open("sqlite", ":memory:")
	if err != nil {
		t.Fatal(err)
	}
	defer db.Close()
	db.SetMaxOpenConns(1)
	s := &Store{db: db}
	old := fstest.MapFS{}
	files, err := listMigrations(migrations)
	if err != nil {
		t.Fatal(err)
	}
	for _, file := range files {
		if file.version > 18 {
			break
		}
		data, err := migrations.ReadFile(file.name)
		if err != nil {
			t.Fatal(err)
		}
		old[file.name] = &fstest.MapFile{Data: data}
	}
	if err := migrate(ctx, db, old); err != nil {
		t.Fatal(err)
	}
	node := testID("node", "a")
	fixtureNode(t, s, node)
	hash := strings.Repeat("a", 64)
	execSQL(t, s, "INSERT INTO credentials(id,purpose,key_id,ciphertext,created_at) VALUES ('cred','proxy_entry','k',x'01','now')")
	execSQL(t, s, "INSERT INTO node_dns_revisions(node_id,revision,outbound,digest) VALUES (?,1,'DIRECT',?)", node, hash)
	execSQL(t, s, "INSERT INTO i03_node_inventory VALUES (?,1,?,x'01',x'02','now','later')", node, hash)
	add := func(protocol, transport string, port int) {
		t.Helper()
		execSQL(t, s, "INSERT INTO node_protocol_defaults VALUES (?,?,1,'127.0.0.1',?,?)", node, protocol, port, transport)
		execSQL(t, s, "INSERT INTO node_port_pools VALUES (?,?,?,?)", node, protocol, port, port)
		execSQL(t, s, "INSERT INTO i03_node_sockets VALUES (?,?,1,?,x'03',?,'not_checked',?,?)", node, protocol, hash, protocol, port, port)
		execSQL(t, s, "INSERT INTO listeners VALUES (?,?,'entry',1,?,'127.0.0.1',?,?,'not_checked','cred',?,1,'none','now')", protocol, node, protocol, port, transport, hash)
	}
	add("trojan", "tcp", 23000)
	execSQL(t, s, "INSERT INTO port_reservations(id,node_id,listener_id,purpose,address,transport,port) VALUES ('port',?,'trojan','listener','127.0.0.1','tcp',23000)", node)
	if err := migrate(ctx, db, migrations); err != nil {
		t.Fatal(err)
	}
	add("tuic", "udp", 23001)
	add("anytls", "tcp", 23002)
	var n int
	if err := db.QueryRow(`SELECT count(*) FROM listeners JOIN node_protocol_defaults USING(node_id,protocol)
		JOIN node_port_pools USING(node_id,protocol) JOIN i03_node_sockets USING(node_id,protocol)
		WHERE listen_port=preferred_port AND preferred_port=start_port AND start_port=pool_first AND spec=x'03'`).Scan(&n); err != nil || n != 3 {
		t.Fatalf("protocol rows = %d, err = %v", n, err)
	}
	rejectSQL(t, s, "DELETE FROM listeners WHERE id='trojan'")
	rejectSQL(t, s, "UPDATE port_reservations SET state='released',cleanup_confirmed_at='now'")
	rejectSQL(t, s, "UPDATE node_protocol_defaults SET protocol='invalid' WHERE protocol='tuic'")
	if err := db.QueryRow("SELECT count(*) FROM b16_traffic_confirmed_entries").Scan(&n); err != nil {
		t.Fatal(err)
	}
	if err := db.QueryRow("SELECT count(*) FROM pragma_foreign_key_check").Scan(&n); err != nil || n != 0 {
		t.Fatalf("invalid foreign keys = %d, err = %v", n, err)
	}
}
