package backup

import (
	"bytes"
	"context"
	"errors"
	"os"
	"path/filepath"
	"testing"
	"time"
)

func TestColdWALSnapshotDoesNotCreateSourceSidecars(t *testing.T) {
	root := t.TempDir()
	source := filepath.Join(root, "controller.db")
	db, err := openDB(source, false)
	if err != nil {
		t.Fatal(err)
	}
	if _, err = db.Exec("PRAGMA journal_mode=WAL; CREATE TABLE cold(id INTEGER PRIMARY KEY); INSERT INTO cold VALUES(42)"); err != nil {
		t.Fatal(err)
	}
	if err = db.Close(); err != nil {
		t.Fatal(err)
	}
	noSidecars := func() {
		t.Helper()
		for _, suffix := range []string{"-wal", "-shm", "-journal"} {
			if _, err := os.Lstat(source + suffix); !os.IsNotExist(err) {
				t.Fatalf("unexpected source %s: %v", suffix, err)
			}
		}
	}
	noSidecars()
	dest := filepath.Join(root, "snapshot.db")
	if err := snapshotDB(context.Background(), source, dest, os.Geteuid()); err != nil {
		t.Fatal(err)
	}
	noSidecars()
	read, err := openDB(dest, true)
	if err != nil {
		t.Fatal(err)
	}
	defer read.Close()
	var id int
	if err := read.QueryRow("SELECT id FROM cold").Scan(&id); err != nil || id != 42 {
		t.Fatal("cold row missing", err)
	}
}

func TestColdSnapshotRejectsUnsafeInputs(t *testing.T) {
	root := t.TempDir()
	source := filepath.Join(root, "controller.db")
	dest := filepath.Join(root, "snapshot.db")
	if err := os.WriteFile(source, []byte("fixture"), 0600); err != nil {
		t.Fatal(err)
	}
	check := func(uid int) {
		t.Helper()
		if err := snapshotDB(context.Background(), source, dest, uid); !errors.Is(err, ErrUnsafe) {
			t.Fatal("unsafe input not refused", err)
		}
		if _, err := os.Lstat(dest); !os.IsNotExist(err) {
			t.Fatal("unexpected snapshot output", err)
		}
	}
	check(os.Geteuid() + 1)
	for _, suffix := range []string{"-wal", "-shm", "-journal"} {
		if err := os.Symlink("missing", source+suffix); err != nil {
			t.Fatal(err)
		}
		check(os.Geteuid())
		if err := os.Remove(source + suffix); err != nil {
			t.Fatal(err)
		}
	}
	if err := os.WriteFile(source+"-journal", []byte("unresolved"), 0600); err != nil {
		t.Fatal(err)
	}
	check(os.Geteuid())
}

func TestWALSnapshotIncludesCommittedRowsWithoutMutatingSource(t *testing.T) {
	root := t.TempDir()
	os.Chmod(root, 0700)
	source := filepath.Join(root, "source.db")
	db, e := openDB(source, false)
	if e != nil {
		t.Fatal(e)
	}
	defer db.Close()
	if _, e = db.Exec("PRAGMA journal_mode=WAL;PRAGMA wal_autocheckpoint=0;CREATE TABLE committed(id INTEGER PRIMARY KEY,value TEXT);INSERT INTO committed VALUES(1,'committed WAL value')"); e != nil {
		t.Fatal(e)
	}
	before, e := os.ReadFile(source)
	if e != nil {
		t.Fatal(e)
	}
	wal, e := os.ReadFile(source + "-wal")
	if e != nil || len(wal) == 0 {
		t.Fatal("fixture did not create WAL", e)
	}
	shm, e := os.ReadFile(source + "-shm")
	if e != nil {
		t.Fatal(e)
	}
	snapshot := filepath.Join(root, "snapshot.db")
	if e = snapshotDB(context.Background(), source, snapshot, os.Geteuid()); e != nil {
		t.Fatal(e)
	}
	read, e := openDB(snapshot, true)
	if e != nil {
		t.Fatal(e)
	}
	defer read.Close()
	var value string
	if e = read.QueryRow("SELECT value FROM committed WHERE id=1").Scan(&value); e != nil || value != "committed WAL value" {
		t.Fatal("committed WAL lost", e)
	}
	after, _ := os.ReadFile(source)
	afterWAL, _ := os.ReadFile(source + "-wal")
	afterSHM, _ := os.ReadFile(source + "-shm")
	if !bytes.Equal(before, after) || !bytes.Equal(wal, afterWAL) || !bytes.Equal(shm, afterSHM) {
		t.Fatal("snapshot mutated source DB/WAL/SHM")
	}
}
func TestEncryptionAuthenticatesAllBytesAndRecoveryKey(t *testing.T) {
	key := bytes.Repeat([]byte{1}, 32)
	b := bundle{Manifest: Manifest{Contract: contract, ID: "fixture", SnapshotAt: time.Now().UTC()}, Files: map[string][]byte{"controller/state/controller.db": []byte("private snapshot")}}
	enumerate(&b)
	raw, e := pack(b, key)
	if e != nil {
		t.Fatal(e)
	}
	if bytes.Contains(raw, []byte("private snapshot")) {
		t.Fatal("plaintext archive")
	}
	got, e := unpack(raw, key)
	if e != nil || !bytes.Equal(got.Files["controller/state/controller.db"], b.Files["controller/state/controller.db"]) {
		t.Fatal(e)
	}
	for _, mutate := range []func([]byte) []byte{func(x []byte) []byte { x[len(x)-1] ^= 1; return x }, func(x []byte) []byte { x[0] ^= 1; return x }, func(x []byte) []byte { return x[:len(x)-1] }} {
		if _, e = unpack(mutate(bytes.Clone(raw)), key); !errors.Is(e, ErrInvalid) {
			t.Fatal("tampered archive accepted")
		}
	}
	if _, e = unpack(raw, bytes.Repeat([]byte{2}, 32)); !errors.Is(e, ErrInvalid) {
		t.Fatal("wrong key accepted")
	}
	b.Files["../outside"] = []byte("escape")
	enumerate(&b)
	if _, e = pack(b, key); !errors.Is(e, ErrInvalid) {
		t.Fatal("unsafe path packed")
	}
}
func TestKeyAndOutputNeverClobber(t *testing.T) {
	root := t.TempDir()
	os.Chmod(root, 0700)
	path := filepath.Join(root, "recovery.key")
	if e := Keygen(path); e != nil {
		t.Fatal(e)
	}
	before, _ := os.ReadFile(path)
	if e := Keygen(path); !errors.Is(e, ErrTarget) {
		t.Fatal("existing key replaced", e)
	}
	after, _ := os.ReadFile(path)
	if !bytes.Equal(before, after) {
		t.Fatal("key changed")
	}
	os.Chmod(path, 0644)
	if _, e := keyFile(path); !errors.Is(e, ErrUnsafe) {
		t.Fatal("public recovery key accepted")
	}
	link := filepath.Join(root, "link")
	os.Symlink("outside", link)
	if e := exclusive(link, []byte("no"), 0600); !errors.Is(e, ErrTarget) {
		t.Fatal("symlink clobbered")
	}
	if separated(filepath.Join(root, "key"), filepath.Join(root, "backup")) {
		t.Fatal("co-located recovery key accepted")
	}
}
func TestLockRefusesRunningSource(t *testing.T) {
	root := t.TempDir()
	os.Chmod(root, 0700)
	os.WriteFile(filepath.Join(root, "process.lock"), nil, 0600)
	first, e := lockState(root)
	if e != nil {
		t.Fatal(e)
	}
	defer first.Close()
	if _, e = lockState(root); !errors.Is(e, ErrBusy) {
		t.Fatal("active lifecycle lock ignored")
	}
}

func TestNodeOnlyLayoutAndPermissions(t *testing.T) {
	c := Component{ID: "agent-000", Role: "agent", ConfigMode: 0640}
	b := bundle{Manifest: Manifest{Components: []Component{c}, Directories: []string{"agent-000/state"}}, Files: map[string][]byte{"agent-000/config.json": []byte("private")}}
	if !layoutValid(b) || hasController(b.Manifest) {
		t.Fatal("node-only recovery layout rejected")
	}
	b.Manifest.Components[0].ConfigMode = 0677
	if layoutValid(b) {
		t.Fatal("unsafe approval mode accepted")
	}
	if readableBy(Owner{UID: 0, GID: 0}, 0600, Owner{UID: 100, GID: 101}) {
		t.Fatal("unreadable service configuration accepted")
	}
	if !readableBy(Owner{UID: 0, GID: 0}, 0644, Owner{UID: 100, GID: 101}) {
		t.Fatal("standard root-owned public approval configuration rejected")
	}
}

// Role binding must require both the independently approved pin and exact bytes.
func TestCompositeControllerRoleBinding(t *testing.T) {
	root := t.TempDir()
	os.Chmod(root, 0700)
	path := filepath.Join(root, "reviewed-controller")
	if e := os.WriteFile(path, []byte("reviewed UI controller"), 0755); e != nil {
		t.Fatal(e)
	}
	raw, _ := os.ReadFile(path)
	for _, o := range []Options{{ControllerBinary: path}, {ControllerSHA256: hash(raw)}, {ControllerBinary: path, ControllerSHA256: hash([]byte("other"))}} {
		if _, e := controllerHash(o, nil); !errors.Is(e, ErrVersion) {
			t.Fatal("missing/wrong independent role pin accepted", e)
		}
	}
	got, e := controllerHash(Options{ControllerBinary: path, ControllerSHA256: hash(raw)}, nil)
	if e != nil || got != hash(raw) {
		t.Fatal("approved composite role refused", e)
	}
	os.WriteFile(path, []byte("replacement"), 0755)
	if _, e = controllerHash(Options{ControllerBinary: path, ControllerSHA256: got}, nil); !errors.Is(e, ErrVersion) {
		t.Fatal("changed executable accepted", e)
	}
}
