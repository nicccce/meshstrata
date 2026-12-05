package storage

import (
	"context"
	"database/sql"
	"path/filepath"
	"testing"
	"testing/fstest"
)

func TestB13MetadataUpgradeReusesLocationWithoutTouchingRuntime(t *testing.T) {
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
		if m.version > 13 {
			continue
		}
		data, e := migrations.ReadFile(m.name)
		if e != nil {
			t.Fatal(e)
		}
		all[m.name] = &fstest.MapFile{Data: data}
		if m.version < 13 {
			old[m.name] = all[m.name]
		}
	}
	if e = migrate(ctx, db, old); e != nil {
		t.Fatal(e)
	}
	_, e = db.Exec(`INSERT INTO nodes(id,name,revision,connection_mode,role,control_address,country,city,manual_location,updated_at) VALUES('node','existing',9,'direct','node','127.0.0.1','中国','上海',1,'original')`)
	if e != nil {
		t.Fatal(e)
	}
	if e = migrate(ctx, db, all); e != nil {
		t.Fatal(e)
	}
	var country, city, updated string
	var revision, manual int
	if e = db.QueryRow(`SELECT country,city,revision,manual_location,updated_at FROM nodes WHERE id='node'`).Scan(&country, &city, &revision, &manual, &updated); e != nil {
		t.Fatal(e)
	}
	if country != "中国" || city != "上海" || revision != 9 || manual != 1 || updated != "original" {
		t.Fatal("existing location/runtime data changed")
	}
	if e = migrate(ctx, db, all); e != nil {
		t.Fatal("repeat migration", e)
	}
}
