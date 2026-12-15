package controller

import (
	"archive/tar"
	"context"
	"crypto/rand"
	"crypto/sha256"
	"database/sql"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/netip"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"time"

	"github.com/nicccce/meshstrata/controller/internal/storage"
	"github.com/nicccce/meshstrata/controller/internal/storage/dbgen"
	"github.com/nicccce/meshstrata/internal/control"
	"github.com/nicccce/meshstrata/internal/domain"
	"github.com/nicccce/meshstrata/internal/httpx"
	"github.com/nicccce/meshstrata/internal/secretstore"
)

// Quickstart release builds link their node archive, signing key and installer
// hashes into the Controller. The defaults are the reviewed B16 Node role.
var nodeReleasePins = "9728b088f66cd7730d512dae4e73b0c3704c6a3d933cc607cfaa8e89f379c337:" +
	"9f76c35df648cd579e126ca5ec32bb39aeeb18c14d0c856258588b5c0e2e2678:" +
	"dfc7704d2a4f6fdcfbcb956e081f7b37539972601522adbc0c4ea448e34509ad"

type installTicket struct {
	node     domain.ID
	plan     control.Pin
	token    string
	endpoint netip.AddrPort
	expires  time.Time
}
type nodeInstaller struct {
	db                      *storage.Store
	cipher                  secretstore.Cipher
	ca                      []byte
	fingerprint, controller string
	mu                      sync.Mutex
	tickets                 map[[32]byte]installTicket
}

func nodeArchive() (*os.File, error) {
	exe, err := os.Executable()
	if err != nil {
		return nil, err
	}
	f, err := os.Open(filepath.Join(filepath.Dir(exe), "meshstrata-node.tar.gz"))
	if err != nil {
		return nil, err
	}
	st, err := f.Stat()
	if err != nil || !st.Mode().IsRegular() || st.Size() > 80<<20 {
		f.Close()
		return nil, os.ErrInvalid
	}
	return f, nil
}

// Read the current encrypted credential and approved plan in one snapshot both
// when issuing and redeeming. Tickets retain no plaintext enrollment material.
func (s *nodeInstaller) input(ctx context.Context, t *installTicket) ([]byte, error) {
	var plan control.SetupPlan
	var token dbgen.B02GetTokenByIDRow
	err := s.db.Read(ctx, func(q *dbgen.Queries) error {
		n, e := q.GetNode(ctx, string(t.node))
		if e != nil || n.RemovedAt.Valid || n.ConnectionMode != "direct" || n.Role != "node" {
			return control.ErrSetup
		}
		row, e := q.SetupLatestPlan(ctx, n.ID)
		if e != nil || control.DecodeSetupJSON(row.Plan, &plan) != nil || !plan.Valid() || plan.NodeID != t.node || plan.Plan != t.plan || int64(plan.NodeRevision) != n.Revision {
			return control.ErrSetup
		}
		if _, e = q.SetupReport(ctx, string(plan.Plan.ID)); !errors.Is(e, sql.ErrNoRows) {
			return control.ErrSetup
		}
		latest, e := q.B02LatestToken(ctx, n.ID)
		if e != nil || latest.RevokedAt.Valid || latest.CsrHash.Valid || (t.token != "" && latest.ID != t.token) {
			return control.ErrSetup
		}
		token, e = q.B02GetTokenByID(ctx, latest.ID)
		if e != nil || token.NodeID != n.ID {
			return control.ErrSetup
		}
		return nil
	})
	if err != nil {
		return nil, err
	}
	expiry, err := time.Parse(time.RFC3339Nano, token.ExpiresAt)
	if err != nil {
		return nil, err
	}
	for _, end := range []time.Time{expiry, plan.ExpiresAt} {
		if end.Before(t.expires) {
			t.expires = end
		}
	}
	if !time.Now().Before(t.expires) {
		return nil, control.ErrSetup
	}
	t.token = token.ID
	raw, err := s.cipher.Open(ctx, secretstore.Binding{Ref: domain.ID(token.ID), Purpose: secretstore.Certificate}, secretstore.Sealed{KeyID: token.KeyID, Ciphertext: token.Ciphertext})
	if err != nil {
		return nil, err
	}
	defer clear(raw)
	return json.Marshal(struct {
		Contract string            `json:"contract"`
		Plan     control.SetupPlan `json:"plan"`
		Token    string            `json:"enrollment_token"`
	}{control.SetupContract, plan, string(raw)})
}

func (s *nodeInstaller) bundle(w io.Writer, f *os.File, input []byte, endpoint netip.AddrPort) error {
	pins := strings.Split(nodeReleasePins, ":")
	if len(pins) != 3 {
		return os.ErrInvalid
	}
	for _, pin := range pins {
		if len(pin) != sha256.Size*2 || strings.ToLower(pin) != pin {
			return os.ErrInvalid
		}
		if _, err := hex.DecodeString(pin); err != nil {
			return os.ErrInvalid
		}
	}
	archiveSHA, keySHA, installerSHA := pins[0], pins[1], pins[2]
	st, err := f.Stat()
	if err != nil {
		return err
	}
	tw := tar.NewWriter(w)
	if err = tw.WriteHeader(&tar.Header{Name: "node.tar.gz", Size: st.Size(), Mode: 0600}); err != nil {
		return err
	}
	hash := sha256.New()
	if _, err = io.Copy(io.MultiWriter(tw, hash), f); err != nil {
		return err
	}
	if hex.EncodeToString(hash.Sum(nil)) != archiveSHA {
		return os.ErrInvalid
	}
	// Use only the configured control origin and a parsed numeric API endpoint.
	run := fmt.Sprintf(`set -eu
tar -xzf node.tar.gz
exec sh ./install.sh --trust-key "$PWD/review-key.pub" --trust-key-sha256 '%s' --installer-sha256 '%s' --controller '%s' --ca-file "$PWD/ca.pem" --ca-fingerprint '%s' --api-endpoint '%s' --approve-local-policy --input-stdin < setup.input
`, keySHA, installerSHA, strings.ReplaceAll(s.controller, "'", "'\\''"), s.fingerprint, endpoint)
	for _, file := range []struct {
		name string
		data []byte
	}{{"ca.pem", s.ca}, {"setup.input", input}, {"run.sh", []byte(run)}} {
		if err = tw.WriteHeader(&tar.Header{Name: file.name, Size: int64(len(file.data)), Mode: 0600}); err != nil {
			return err
		}
		if _, err = tw.Write(file.data); err != nil {
			return err
		}
	}
	return tw.Close()
}

func (s *nodeInstaller) issue(w http.ResponseWriter, r *http.Request) {
	var in struct {
		Plan     control.Pin `json:"plan"`
		Endpoint string      `json:"api_endpoint"`
	}
	raw, err := io.ReadAll(http.MaxBytesReader(w, r.Body, 4096))
	node := domain.ID(r.PathValue("id"))
	if err != nil || !node.Valid() || r.URL.RawQuery != "" || r.URL.ForceQuery || r.Header.Get("Content-Type") != "application/json" || control.DecodeSetupJSON(raw, &in) != nil || !in.Plan.Valid() {
		httpx.Error(w, 400, "INVALID_ARGUMENT")
		return
	}
	ep, err := netip.ParseAddrPort(in.Endpoint)
	if err != nil || !ep.Addr().Is4() || ep.Port() == 0 || ep.Addr().IsUnspecified() || ep.Addr().IsMulticast() {
		httpx.Error(w, 400, "INVALID_ARGUMENT")
		return
	}
	t := installTicket{node: node, plan: in.Plan, endpoint: ep, expires: time.Now().UTC().Add(5 * time.Minute)}
	input, err := s.input(r.Context(), &t)
	if err != nil {
		httpx.Error(w, 409, "INSTALL_PLAN_OR_TOKEN_STALE")
		return
	}
	defer clear(input)
	f, err := nodeArchive()
	if err != nil {
		httpx.Error(w, 503, "INSTALL_PACKAGE_UNAVAILABLE")
		return
	}
	defer f.Close()
	digest := sha256.New()
	if s.bundle(digest, f, input, ep) != nil {
		httpx.Error(w, 503, "INSTALL_PACKAGE_UNTRUSTED")
		return
	}
	var key [32]byte
	rand.Read(key[:])
	code := hex.EncodeToString(key[:])
	if !s.put(code, t) {
		httpx.Error(w, 429, "RATE_LIMITED")
		return
	}
	httpx.JSON(w, 200, map[string]any{"ticket": code, "sha256": hex.EncodeToString(digest.Sum(nil)), "expires_at": t.expires})
}

func (s *nodeInstaller) put(code string, t installTicket) bool {
	s.mu.Lock()
	defer s.mu.Unlock()
	now := time.Now()
	if !now.Before(t.expires) {
		return false
	}
	for k, v := range s.tickets {
		if v.node == t.node || !now.Before(v.expires) {
			delete(s.tickets, k)
		}
	}
	if len(s.tickets) >= 256 {
		return false
	}
	s.tickets[sha256.Sum256([]byte(code))] = t
	return true
}
func (s *nodeInstaller) take(code []byte) (installTicket, bool) {
	s.mu.Lock()
	defer s.mu.Unlock()
	key := sha256.Sum256(code)
	t, ok := s.tickets[key]
	delete(s.tickets, key)
	return t, ok && time.Now().Before(t.expires)
}

func (s *nodeInstaller) redeem(w http.ResponseWriter, r *http.Request) {
	w.Header().Set("Cache-Control", "no-store")
	w.Header().Set("Referrer-Policy", "no-referrer")
	w.Header().Set("X-Content-Type-Options", "nosniff")
	raw, err := io.ReadAll(http.MaxBytesReader(w, r.Body, 64))
	defer clear(raw)
	if err != nil || len(raw) != 64 || r.URL.RawQuery != "" || r.URL.ForceQuery || r.URL.RawPath != "" {
		httpx.Error(w, 404, "NOT_FOUND")
		return
	}
	t, ok := s.take(raw)
	if !ok {
		httpx.Error(w, 404, "NOT_FOUND")
		return
	}
	input, err := s.input(r.Context(), &t)
	if err != nil {
		httpx.Error(w, 404, "NOT_FOUND")
		return
	}
	defer clear(input)
	f, err := nodeArchive()
	if err != nil {
		httpx.Error(w, 503, "INSTALL_PACKAGE_UNAVAILABLE")
		return
	}
	defer f.Close()
	// Large downloads need a separate deadline from ordinary JSON responses.
	_ = http.NewResponseController(w).SetWriteDeadline(time.Now().Add(5 * time.Minute))
	w.Header().Set("Content-Type", "application/x-tar")
	w.Header().Set("Content-Disposition", `attachment; filename="meshstrata-node.tar"`)
	if s.bundle(w, f, input, t.endpoint) != nil {
		panic(http.ErrAbortHandler)
	}
}
