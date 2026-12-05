package storage

import (
	"context"
	"database/sql"
	"path/filepath"
	"testing"
	"testing/fstest"
)

func TestB13LocationUpgradePreservesManualMetadata(t *testing.T) {
	ctx := context.Background()
	db, e := sql.Open("sqlite", filepath.Join(t.TempDir(), "upgrade.db"))
	if e != nil {
		t.Fatal(e)
	}
	defer db.Close()
	db.SetMaxOpenConns(1)
	old, all := fstest.MapFS{}, fstest.MapFS{}
	list, e := listMigrations(migrations)
	if e != nil {
		t.Fatal(e)
	}
	for _, m := range list {
		if m.version > 14 {
			continue
		}
		data, e := migrations.ReadFile(m.name)
		if e != nil {
			t.Fatal(e)
		}
		all[m.name] = &fstest.MapFile{Data: data}
		if m.version < 14 {
			old[m.name] = all[m.name]
		}
	}
	if e = migrate(ctx, db, old); e != nil {
		t.Fatal(e)
	}
	for _, query := range []string{`INSERT INTO nodes(id,name,revision,connection_mode,role,control_address,country,city,manual_location,updated_at) VALUES('node','existing',9,'direct','node','127.0.0.1',NULL,NULL,1,'original')`, `INSERT INTO b13_node_metadata(node_id,revision,regulation,updated_at) VALUES('node',4,'strong_regulation','manual')`, `INSERT INTO b13_node_tags(node_id,position,tag) VALUES('node',0,'retained')`} {
		if _, e = db.Exec(query); e != nil {
			t.Fatal(e)
		}
	}
	if e = migrate(ctx, db, all); e != nil {
		t.Fatal(e)
	}
	var runtime, manual, display, enabled, revision int
	var country, city sql.NullString
	var updated, regulation, tag string
	if e = db.QueryRow(`SELECT n.revision,n.country,n.city,n.manual_location,n.updated_at,m.revision,m.regulation,t.tag FROM nodes n JOIN b13_node_metadata m ON n.id=m.node_id JOIN b13_node_tags t ON t.node_id=n.id`).Scan(&runtime, &country, &city, &manual, &updated, &display, &regulation, &tag); e != nil {
		t.Fatal(e)
	}
	if runtime != 9 || country.Valid || city.Valid || manual != 1 || updated != "original" || display != 4 || regulation != "strong_regulation" || tag != "retained" {
		t.Fatal("upgrade changed manual clear, tags or runtime")
	}
	if e = db.QueryRow(`SELECT revision,enabled FROM b13_location_settings`).Scan(&revision, &enabled); e != nil || revision != 1 || enabled != 0 {
		t.Fatal("provider must start disabled", e)
	}
	if e = migrate(ctx, db, all); e != nil {
		t.Fatal("repeat upgrade", e)
	}
}
