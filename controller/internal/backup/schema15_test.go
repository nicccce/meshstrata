package backup

import (
	"bytes"
	"context"
	"crypto/x509"
	"encoding/pem"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	agentbackup "github.com/nicccce/meshstrata/agent/backup"
	"github.com/nicccce/meshstrata/controller/internal/secrets"
	"github.com/nicccce/meshstrata/installer/node"
	"github.com/nicccce/meshstrata/internal/config"
	"github.com/nicccce/meshstrata/internal/domain"
	"github.com/nicccce/meshstrata/internal/pki"
	"github.com/nicccce/meshstrata/internal/secretstore"
)

// The release is an already-verified-role fixture. No candidate is built or
// signed here. Public entry role verification is covered by installer/node;
// these tests exercise the complete encrypted backup/publication pipelines.
func controllerRecoveryFixture(t *testing.T, schema int) (Options, *node.Package, []byte) {
	t.Helper()
	ctx := context.Background()
	root := t.TempDir()
	os.Chmod(root, 0700)
	state := filepath.Join(root, "state")
	os.Mkdir(state, 0700)
	os.WriteFile(filepath.Join(state, "process.lock"), nil, 0600)
	now := time.Now().UTC()
	ca, caKey, err := pki.GenerateCA(now)
	if err != nil {
		t.Fatal(err)
	}
	defer clear(caKey)
	server, err := ca.ServerCertificate([]string{"localhost"}, now)
	if err != nil {
		t.Fatal(err)
	}
	serverKey, _ := x509.MarshalPKCS8PrivateKey(server.PrivateKey)
	certPath, tlsPath, caPath, keyPath := filepath.Join(root, "cert.pem"), filepath.Join(root, "tls.pem"), filepath.Join(root, "ca.pem"), filepath.Join(root, "cipher.key")
	for path, data := range map[string][]byte{certPath: pem.EncodeToMemory(&pem.Block{Type: "CERTIFICATE", Bytes: server.Certificate[0]}), tlsPath: pem.EncodeToMemory(&pem.Block{Type: "PRIVATE KEY", Bytes: serverKey}), caPath: ca.PEM, keyPath: bytes.Repeat([]byte{4}, 32)} {
		if err := os.WriteFile(path, data, 0600); err != nil {
			t.Fatal(err)
		}
	}
	cipher, err := secrets.New(secrets.Options{CurrentKeyID: "test-v1", KeyFiles: map[string]string{"test-v1": keyPath}})
	if err != nil {
		t.Fatal(err)
	}
	db, err := openDB(filepath.Join(state, "controller.db"), false)
	if err != nil {
		t.Fatal(err)
	}
	exec := func(query string, args ...any) {
		t.Helper()
		if _, err := db.Exec(query, args...); err != nil {
			t.Fatal(err)
		}
	}
	exec("PRAGMA foreign_keys=OFF")
	exec("CREATE TABLE schema_migrations(version INTEGER PRIMARY KEY)")
	files, _ := filepath.Glob("../storage/migrations/*.sql")
	if len(files) < schema {
		t.Fatal("missing migrations for historical fixture")
	}
	for i, path := range files[:schema] {
		if !strings.HasPrefix(filepath.Base(path), fmt.Sprintf("%03d_", i+1)) {
			t.Fatal("migration gap in fixture", path)
		}
		raw, err := os.ReadFile(path)
		if err != nil {
			t.Fatal(err)
		}
		exec(string(raw))
		exec("INSERT INTO schema_migrations VALUES(?)", i+1)
	}
	exec("PRAGMA foreign_keys=ON")
	exec("INSERT INTO app_metadata VALUES('instance_id','test_authority_123456')")
	exec("UPDATE b01_auth_state SET initialized=1")
	exec("INSERT INTO b01_administrator VALUES(1,'admin','fixture password hash',1,1,1)")
	exec("INSERT INTO b01_sessions VALUES(?,1,1,1,100)", bytes.Repeat([]byte{5}, 32))
	ref := domain.ID("credential_" + strings.Repeat("a", 32))
	sealed, err := cipher.Seal(ctx, secretstore.Binding{Ref: ref, Purpose: secretstore.ManagementCA}, caKey)
	if err != nil {
		t.Fatal(err)
	}
	exec("INSERT INTO credentials(id,purpose,key_id,ciphertext,created_at) VALUES(?,?,?,?,?)", ref, secretstore.ManagementCA, sealed.KeyID, sealed.Ciphertext, now.Format(time.RFC3339Nano))
	exec("INSERT INTO b02_management_ca VALUES(1,?,?)", ca.PEM, ref)
	var policy []byte
	if schema == 15 {
		location := domain.ID("credential_" + strings.Repeat("b", 32))
		sealed, err := cipher.Seal(ctx, secretstore.Binding{Ref: location, Purpose: secretstore.LocationAPI}, []byte("fixture-provider-credential"))
		if err != nil {
			t.Fatal(err)
		}
		exec("INSERT INTO credentials(id,purpose,key_id,ciphertext,created_at) VALUES(?,?,?,?,?)", location, secretstore.LocationAPI, sealed.KeyID, sealed.Ciphertext, now.Format(time.RFC3339Nano))
		exec("UPDATE b13_location_settings SET credential_ref=?,revision=4", location)
		nodeID := "node_" + strings.Repeat("c", 32)
		exec("INSERT INTO nodes(id,name,connection_mode,role,control_address,country,city,manual_location,updated_at) VALUES(?,'manual clear','direct','node','192.0.2.1','',NULL,1,?)", nodeID, now.Format(time.RFC3339Nano))
		exec("INSERT INTO b13_node_metadata VALUES(?,3,'weak_regulation',?)", nodeID, now.Format(time.RFC3339Nano))
		exec("INSERT INTO b13_node_tags VALUES(?,0,'kept-tag')", nodeID)
		until := now.Add(-time.Hour)
		exec("UPDATE settings SET revision=17,log_level='info'")
		exec("UPDATE b16_log_policy SET configured=1,debug_until=?", until.Format(time.RFC3339Nano))
		exec("INSERT INTO b16_log_requests VALUES('fixture-operation',?,17,?)", strings.Repeat("d", 64), now.Format(time.RFC3339Nano))
		policy = recoveryPolicy(t, state)
		record, _ := agentbackup.DecodeLogPolicy(policy)
		record.Command.DebugUntil, record.Consumed = &until, true
		policy = jsonBytes(record)
		os.WriteFile(filepath.Join(state, agentbackup.ManagedLogPolicy), policy, 0600)
	}
	db.Close()
	cfg := config.Controller{Common: config.Common{StateDir: state, LogLevel: "warn"}, ListenAddress: "127.0.0.1:8443", Secure: &config.ControllerSecure{TLSCertFile: certPath, TLSKeyFile: tlsPath, WebCAFile: caPath, AllowedOrigins: []string{"https://localhost:8443"}, CurrentKeyID: "test-v1", KeyFiles: map[string]string{"test-v1": keyPath}, ControlListenAddress: "127.0.0.1:8444", ControllerURL: "https://localhost:8444", ServerNames: []string{"localhost"}}}
	cfgPath := filepath.Join(root, "controller.json")
	os.WriteFile(cfgPath, jsonBytes(cfg), 0600)
	keys, archives := filepath.Join(root, "keys"), filepath.Join(root, "archives")
	os.Mkdir(keys, 0700)
	os.Mkdir(archives, 0700)
	recoveryKey := filepath.Join(keys, "recovery.key")
	if err := Keygen(recoveryKey); err != nil {
		t.Fatal(err)
	}
	role := []byte(fmt.Sprintf("verified role fixture schema%d", schema))
	p := &node.Package{Digest: hash(role), Manifest: node.Manifest{BuildCommit: fmt.Sprintf("exact-fixture-schema%d", schema)}, Files: map[string][]byte{"meshstrata-controller": role, "meshstrata-agent": []byte("exact verified agent")}}
	return Options{Config: cfgPath, KeyFile: recoveryKey, Output: filepath.Join(archives, "cold.msb"), Target: filepath.Join(root, "restored"), Stopped: true, RollbackAcknowledged: true}, p, policy
}

func TestColdBackupEmptyRestoreLegacy12AndSettings15(t *testing.T) {
	for _, schema := range []int{12, 15} {
		t.Run(fmt.Sprintf("schema%d", schema), func(t *testing.T) {
			o, release, expectedPolicy := controllerRecoveryFixture(t, schema)
			ctx := context.Background()
			backed, err := backupVerified(ctx, o, release, schema, timeNow())
			if err != nil {
				t.Fatal("cold backup", err)
			}
			o.Input = o.Output
			restored, err := restoreVerified(ctx, o, release, schema, timeNow())
			if err != nil || restored.BackupID != backed.BackupID || !restored.AdminSessionsInvalidated {
				t.Fatal("empty-target restore", err, restored)
			}
			state := filepath.Join(o.Target, "controller/state")
			db, err := openDB(filepath.Join(state, "controller.db"), true)
			if err != nil {
				t.Fatal(err)
			}
			defer db.Close()
			var sessions, versions int
			db.QueryRow("SELECT COUNT(*) FROM b01_sessions").Scan(&sessions)
			db.QueryRow("SELECT COUNT(*) FROM schema_migrations").Scan(&versions)
			if sessions != 0 || versions != schema {
				t.Fatal("session invalidation/schema changed", sessions, versions)
			}
			actual, err := agentbackup.ReadLogPolicy(state)
			if err != nil || !bytes.Equal(actual, expectedPolicy) {
				t.Fatal("persistent policy changed in transit", err)
			}
			if schema == 15 {
				var manual, receipts, configured int
				var country, tag, regulation string
				db.QueryRow("SELECT manual_location,country FROM nodes").Scan(&manual, &country)
				db.QueryRow("SELECT tag FROM b13_node_tags").Scan(&tag)
				db.QueryRow("SELECT regulation FROM b13_node_metadata").Scan(&regulation)
				db.QueryRow("SELECT COUNT(*) FROM b16_log_requests WHERE operation_revision=17").Scan(&receipts)
				db.QueryRow("SELECT configured FROM b16_log_policy").Scan(&configured)
				if manual != 1 || country != "" || tag != "kept-tag" || regulation != "weak_regulation" || receipts != 1 || configured != 1 {
					t.Fatal("B13 metadata or B16 desired/receipt lost")
				}
			}
			// Exact role/profile binding is unchanged, including a separately
			// pinned Controller. Failed checks leave their target nonexistent.
			for _, change := range []string{"agent", "controller", "product", "commit", "schema"} {
				bad := *release
				bad.Files = map[string][]byte{}
				for k, v := range release.Files {
					bad.Files[k] = bytes.Clone(v)
				}
				badOptions := o
				badOptions.Target += "-" + change
				count := schema
				switch change {
				case "agent", "controller":
					bad.Files["meshstrata-"+change] = []byte("different binary")
				case "product":
					bad.Digest = hash([]byte("different signed index"))
				case "commit":
					bad.Manifest.BuildCommit = "different build"
				case "schema":
					count = 27 - schema
				}
				if _, err := restoreVerified(ctx, badOptions, &bad, count, timeNow()); !errors.Is(err, ErrVersion) {
					t.Fatal("wrong profile accepted", change, err)
				}
				if _, err := os.Lstat(badOptions.Target); !os.IsNotExist(err) {
					t.Fatal("failed restore created target", change)
				}
			}
			if _, err := Restore(ctx, o); !errors.Is(err, ErrTarget) {
				t.Fatal("public restore accepted existing target", err)
			}
		})
	}
}

func TestOriginalSignedSchema12PublicEntrypoints(t *testing.T) {
	releaseDir := os.Getenv("MESHSTRATA_RECOVERY_LEGACY_RELEASE")
	if releaseDir == "" {
		t.Skip("optional read-only original signed release fixture not supplied")
	}
	o, _, _ := controllerRecoveryFixture(t, 12)
	o.ReleaseDir = releaseDir
	o.TrustKey = filepath.Join(releaseDir, "review-key.pub")
	// Original independently reviewed B16 key file hash, never a pin derived
	// from the same input at test time. No release private key is read or used.
	o.TrustSHA = "9f76c35df648cd579e126ca5ec32bb39aeeb18c14d0c856258588b5c0e2e2678"
	backed, err := Backup(context.Background(), o)
	if err != nil {
		t.Fatal("original signed release public backup", err)
	}
	o.Input = o.Output
	restored, err := Restore(context.Background(), o)
	if err != nil || restored.BackupID != backed.BackupID {
		t.Fatal("original signed release public restore", err)
	}
	newer, _, _ := controllerRecoveryFixture(t, 15)
	newer.ReleaseDir, newer.TrustKey, newer.TrustSHA = o.ReleaseDir, o.TrustKey, o.TrustSHA
	if _, err := Backup(context.Background(), newer); !errors.Is(err, ErrVersion) {
		t.Fatal("original schema12 product accepted schema15 database", err)
	}
	if _, err := os.Lstat(newer.Output); !os.IsNotExist(err) {
		t.Fatal("incompatible backup published an archive")
	}
}
