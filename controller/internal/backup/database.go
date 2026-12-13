package backup

import (
	"context"
	"crypto/sha256"
	"crypto/tls"
	"crypto/x509"
	"database/sql"
	"encoding/hex"
	"io"
	"net/url"
	"os"
	"path/filepath"
	"sort"
	"strconv"
	"strings"
	"syscall"
	"time"

	"github.com/nicccce/meshstrata/controller/internal/secrets"
	"github.com/nicccce/meshstrata/internal/config"
	"github.com/nicccce/meshstrata/internal/domain"
	"github.com/nicccce/meshstrata/internal/logging"
	"github.com/nicccce/meshstrata/internal/pki"
	"github.com/nicccce/meshstrata/internal/secretstore"
	_ "modernc.org/sqlite"
)

type DatabaseInfo struct {
	SchemaVersions       []int  `json:"schema_versions"`
	InstanceID           string `json:"instance_id"`
	ManagementCA         string `json:"management_ca_sha256"`
	EncryptedRecords     int    `json:"encrypted_records"`
	RevokedSubscriptions int    `json:"revoked_subscriptions"`
	ActiveSubscriptions  int    `json:"active_subscriptions"`
}

func openDB(path string, readonly bool) (*sql.DB, error) {
	u := url.URL{Scheme: "file", Path: path}
	q := u.Query()
	if readonly {
		q.Set("mode", "ro")
	}
	q.Add("_pragma", "busy_timeout(2000)")
	q.Add("_pragma", "foreign_keys(1)")
	u.RawQuery = q.Encode()
	db, e := sql.Open("sqlite", u.String())
	if e != nil {
		return nil, ErrInvalid
	}
	db.SetMaxOpenConns(1)
	if e = db.Ping(); e != nil {
		db.Close()
		return nil, ErrInvalid
	}
	return db, nil
}
func schemaCount(inventory map[string]string) (int, error) {
	names := []string{}
	for name := range inventory {
		if strings.HasPrefix(name, "controller/internal/storage/migrations/") && strings.HasSuffix(name, ".sql") {
			names = append(names, filepath.Base(name))
		}
	}
	sort.Strings(names)
	for i, n := range names {
		if !strings.HasPrefix(n, strconv.Itoa(1001 + i)[1:]+"_") {
			return 0, ErrVersion
		}
	}
	if len(names) == 0 {
		return 0, ErrVersion
	}
	return len(names), nil
}

func releaseSchema(inventory map[string]string) (int, error) {
	n, err := schemaCount(inventory)
	if err != nil || n != 12 && n != 15 {
		return 0, ErrVersion
	}
	if n == 15 {
		for _, name := range []string{"013_b13_node_metadata.sql", "014_b13_location.sql", "015_b16_log_policy.sql"} {
			if len(inventory["controller/internal/storage/migrations/"+name]) != 64 {
				return 0, ErrVersion
			}
		}
	}
	return n, nil
}

// The caller holds process.lock for the stopped Controller. Even a mode=ro
// SQLite connection can create WAL/SHM files next to a clean WAL-mode DB.
// Stage the DB and any WAL together under that lock. SQLite rebuilds the WAL
// index in private scratch and VACUUM INTO exports just the committed rows.
func snapshotDB(ctx context.Context, source, dest string, uid int) error {
	files, e := coldInputs(source, uid)
	if e != nil {
		return e
	}
	work, e := os.MkdirTemp(filepath.Dir(dest), "cold-input-")
	if e != nil {
		return e
	}
	defer os.RemoveAll(work)
	input := filepath.Join(work, "controller.db")
	for suffix, info := range files {
		if e := ctx.Err(); e != nil {
			return e
		}
		if err := stageColdFile(source+suffix, input+suffix, info); err != nil {
			return err
		}
	}
	// Recheck the pair together. A WAL appearing/disappearing or a checkpoint
	// during either copy invalidates the whole input.
	after, e := coldInputs(source, uid)
	if e != nil || len(after) != len(files) {
		return ErrBusy
	}
	for name, before := range files {
		now := after[name]
		if now == nil || !os.SameFile(now, before) || now.Size() != before.Size() ||
			now.Sys().(*syscall.Stat_t).Ctim != before.Sys().(*syscall.Stat_t).Ctim {
			return ErrBusy
		}
	}
	db, e := openDB(input, true)
	if e != nil {
		return e
	}
	defer db.Close()
	if _, e = db.ExecContext(ctx, "VACUUM INTO ?", dest); e != nil {
		return ErrInvalid
	}
	return nil
}

func coldInputs(source string, uid int) (map[string]os.FileInfo, error) {
	if _, err := os.Lstat(source + "-journal"); !os.IsNotExist(err) {
		return nil, ErrUnsafe
	}
	files := make(map[string]os.FileInfo, 2)
	for _, suffix := range []string{"", "-wal", "-shm"} {
		info, err := os.Lstat(source + suffix)
		if suffix != "" && os.IsNotExist(err) {
			continue
		}
		if err != nil || !info.Mode().IsRegular() || info.Mode().Perm()&0022 != 0 ||
			info.Sys().(*syscall.Stat_t).Nlink != 1 || owner(info).UID != uid {
			return nil, ErrUnsafe
		}
		if suffix != "-shm" {
			files[suffix] = info
		}
	}
	return files, nil
}

func stageColdFile(source, dest string, expected os.FileInfo) error {
	src, err := os.OpenFile(source, os.O_RDONLY|syscall.O_NOFOLLOW|syscall.O_NONBLOCK, 0)
	if err != nil {
		return ErrUnsafe
	}
	defer src.Close()
	current, err := src.Stat()
	if err != nil || !os.SameFile(current, expected) {
		return ErrUnsafe
	}
	out, err := os.OpenFile(dest, os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0600)
	if err != nil {
		return err
	}
	_, err = io.CopyN(out, src, expected.Size())
	closeErr := out.Close()
	if err != nil {
		return err
	}
	return closeErr
}

func inspectDB(ctx context.Context, path string, cfg config.Controller, expected int) (DatabaseInfo, error) {
	info := DatabaseInfo{}
	db, e := openDB(path, true)
	if e != nil {
		return info, e
	}
	defer db.Close()
	var integrity string
	if e = db.QueryRowContext(ctx, "PRAGMA integrity_check").Scan(&integrity); e != nil || integrity != "ok" {
		return info, ErrInvalid
	}
	rows, e := db.QueryContext(ctx, "PRAGMA foreign_key_check")
	if e != nil {
		return info, ErrInvalid
	}
	bad := rows.Next()
	e = rows.Err()
	rows.Close()
	if bad || e != nil {
		return info, ErrInvalid
	}
	rows, e = db.QueryContext(ctx, "SELECT version FROM schema_migrations ORDER BY version")
	if e != nil {
		return info, ErrVersion
	}
	for rows.Next() {
		var n int
		if rows.Scan(&n) != nil || n != len(info.SchemaVersions)+1 {
			rows.Close()
			return info, ErrVersion
		}
		info.SchemaVersions = append(info.SchemaVersions, n)
	}
	e = rows.Err()
	rows.Close()
	if e != nil || len(info.SchemaVersions) != expected {
		return info, ErrVersion
	}
	if db.QueryRowContext(ctx, "SELECT value FROM app_metadata WHERE key='instance_id'").Scan(&info.InstanceID) != nil || info.InstanceID == "" || cfg.Secure == nil {
		return info, ErrInvalid
	}
	if expected == 15 {
		if e = inspectSettings15(ctx, db); e != nil {
			return info, e
		}
	}
	certPEM, e := os.ReadFile(cfg.Secure.TLSCertFile)
	if e != nil {
		return info, ErrInvalid
	}
	keyPEM, e := os.ReadFile(cfg.Secure.TLSKeyFile)
	if e != nil {
		return info, ErrInvalid
	}
	defer clear(keyPEM)
	pair, e := tls.X509KeyPair(certPEM, keyPEM)
	if e != nil {
		return info, ErrInvalid
	}
	leaf, e := x509.ParseCertificate(pair.Certificate[0])
	if e != nil {
		return info, ErrInvalid
	}
	rootsPEM, e := os.ReadFile(cfg.Secure.WebCAFile)
	if e != nil {
		return info, ErrInvalid
	}
	roots := x509.NewCertPool()
	if !roots.AppendCertsFromPEM(rootsPEM) {
		return info, ErrInvalid
	}
	intermediates := x509.NewCertPool()
	for _, der := range pair.Certificate[1:] {
		c, e := x509.ParseCertificate(der)
		if e != nil {
			return info, ErrInvalid
		}
		intermediates.AddCert(c)
	}
	for _, origin := range cfg.Secure.AllowedOrigins {
		u, e := url.Parse(origin)
		if e != nil || u.Scheme != "https" || u.Hostname() == "" {
			return info, ErrInvalid
		}
		if _, e = leaf.Verify(x509.VerifyOptions{Roots: roots, Intermediates: intermediates, DNSName: u.Hostname(), CurrentTime: leaf.NotBefore.Add(time.Second)}); e != nil {
			return info, ErrInvalid
		}
	}
	// Verify cryptographic binding at issue time. Expired TLS/management
	// credentials still need ordinary renewal before exposure; recovery never
	// changes expiry dates or manufactures a fresh identity.
	var initialized, administrators int
	if db.QueryRowContext(ctx, "SELECT initialized FROM b01_auth_state WHERE id=1").Scan(&initialized) != nil || db.QueryRowContext(ctx, "SELECT COUNT(*) FROM b01_administrator").Scan(&administrators) != nil || initialized != 1 || administrators != 1 {
		return info, ErrInvalid
	}
	c, e := secrets.New(secrets.Options{CurrentKeyID: cfg.Secure.CurrentKeyID, KeyFiles: cfg.Secure.KeyFiles})
	if e != nil {
		return info, ErrInvalid
	}
	// Bindings below are the existing owners' persisted contracts. No ciphertext
	// is decoded with a guessed purpose or repaired/re-keyed during recovery.
	queries := []string{
		"SELECT id,purpose,key_id,ciphertext FROM credentials",
		"SELECT id,'release_bundle',key_id,ciphertext FROM b04_artifacts",
		"SELECT secret_ref,'route_release_plan',key_id,ciphertext FROM b06_publication_nodes",
		"SELECT secret_ref,'route_release_plan',key_id,ciphertext FROM b06_entry_plans",
		"SELECT secret_ref,'route_release_plan',key_id,ciphertext FROM i03c_entry_plan_history",
		"SELECT credential_ref,'internal_proxy',key_id,ciphertext FROM b06_link_candidates",
		"SELECT id,'egress_proxy',key_id,ciphertext FROM b06_egress_credentials",
	}
	for _, query := range queries {
		rows, e = db.QueryContext(ctx, query)
		if e != nil {
			return info, ErrInvalid
		}
		for rows.Next() {
			var id, purpose, kid string
			var b []byte
			if rows.Scan(&id, &purpose, &kid, &b) != nil {
				rows.Close()
				return info, ErrInvalid
			}
			plain, e := c.Open(ctx, secretstore.Binding{Ref: domain.ID(id), Purpose: secretstore.Purpose(purpose)}, secretstore.Sealed{KeyID: kid, Ciphertext: b})
			clear(plain)
			if e != nil {
				rows.Close()
				return info, ErrInvalid
			}
			info.EncryptedRecords++
		}
		e = rows.Err()
		rows.Close()
		if e != nil {
			return info, ErrInvalid
		}
	}
	rows, e = db.QueryContext(ctx, "SELECT id,subscription_id,token_version,key_id,ciphertext FROM subscription_download_credentials")
	if e != nil {
		return info, ErrInvalid
	}
	for rows.Next() {
		var id, sub, kid string
		var v int64
		var b []byte
		if rows.Scan(&id, &sub, &v, &kid, &b) != nil {
			rows.Close()
			return info, ErrInvalid
		}
		h := sha256.Sum256([]byte(sub + "\x00" + id + "\x00" + strconv.FormatInt(v, 10)))
		binding := secretstore.Binding{Ref: domain.ID("sub_token_" + hex.EncodeToString(h[:16])), Purpose: secretstore.SubscriptionDownload}
		plain, e := c.Open(ctx, binding, secretstore.Sealed{KeyID: kid, Ciphertext: b})
		clear(plain)
		if e != nil {
			rows.Close()
			return info, ErrInvalid
		}
		info.EncryptedRecords++
	}
	e = rows.Err()
	rows.Close()
	if e != nil {
		return info, ErrInvalid
	}
	var cert, key []byte
	var ref, kid string
	e = db.QueryRowContext(ctx, "SELECT a.certificate,c.id,c.key_id,c.ciphertext FROM b02_management_ca a JOIN credentials c ON c.id=a.credential_ref").Scan(&cert, &ref, &kid, &key)
	if e != nil {
		return info, ErrInvalid
	}
	plain, e := c.Open(ctx, secretstore.Binding{Ref: domain.ID(ref), Purpose: secretstore.ManagementCA}, secretstore.Sealed{KeyID: kid, Ciphertext: key})
	if e != nil {
		return info, ErrInvalid
	}
	defer clear(plain)
	ca, e := pki.LoadCA(cert, plain, timeNow())
	if e != nil {
		return info, ErrInvalid
	}
	info.ManagementCA = pki.Fingerprint(ca.Certificate)
	if db.QueryRowContext(ctx, "SELECT COUNT(*) FROM subscriptions WHERE revoked_at IS NOT NULL").Scan(&info.RevokedSubscriptions) != nil || db.QueryRowContext(ctx, "SELECT COUNT(*) FROM subscriptions WHERE revoked_at IS NULL").Scan(&info.ActiveSubscriptions) != nil {
		return info, ErrInvalid
	}
	return info, nil
}

func inspectSettings15(ctx context.Context, db *sql.DB) error {
	var revision int64
	var configured int
	var until sql.NullString
	var policy logging.PolicySpec
	if db.QueryRowContext(ctx, `SELECT s.revision,s.log_level,s.log_file_bytes,s.log_files,s.log_total_bytes,s.log_retention_seconds,p.configured,p.debug_until FROM settings s JOIN b16_log_policy p ON p.id=s.id WHERE s.id=1`).Scan(&revision, &policy.Level, &policy.FileBytes, &policy.Files, &policy.TotalBytes, &policy.RetentionSeconds, &configured, &until) != nil || revision < 1 || revision > 9007199254740991 || configured < 0 || configured > 1 || !policy.Valid(configured == 0) {
		return ErrInvalid
	}
	if until.Valid {
		at, err := time.Parse(time.RFC3339Nano, until.String)
		if err != nil || at.IsZero() || configured != 1 {
			return ErrInvalid
		}
	}
	var bad int
	if db.QueryRowContext(ctx, `SELECT COUNT(*) FROM b13_location_settings s LEFT JOIN credentials c ON c.id=s.credential_ref WHERE s.credential_ref IS NOT NULL AND (c.id IS NULL OR c.purpose!='location_api' OR c.revoked_at IS NOT NULL)`).Scan(&bad) != nil || bad != 0 {
		return ErrInvalid
	}
	return nil
}
func clearSessions(ctx context.Context, path string) error {
	db, e := openDB(path, false)
	if e != nil {
		return e
	}
	defer db.Close()
	if _, e = db.ExecContext(ctx, "DELETE FROM b01_sessions"); e != nil {
		return ErrInvalid
	}
	if _, e = db.ExecContext(ctx, "PRAGMA wal_checkpoint(TRUNCATE)"); e != nil {
		return ErrInvalid
	}
	return nil
}
func nodeKnown(ctx context.Context, path, node, cert string, epoch domain.Revision) bool {
	db, e := openDB(path, true)
	if e != nil {
		return false
	}
	defer db.Close()
	var n int
	return db.QueryRowContext(ctx, "SELECT COUNT(*) FROM b02_node_certificates c JOIN nodes n ON n.id=c.node_id WHERE c.node_id=? AND c.fingerprint=? AND n.revocation_epoch=?", node, cert, epoch).Scan(&n) == nil && n == 1
}
