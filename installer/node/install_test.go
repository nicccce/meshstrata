package node

import (
	"bytes"
	"context"
	"crypto/ed25519"
	"crypto/rand"
	"crypto/x509"
	"encoding/pem"
	"errors"
	"os"
	"path/filepath"
	"testing"
	"time"

	"github.com/nicccce/meshstrata/internal/control"
	"github.com/nicccce/meshstrata/internal/domain"
	"github.com/nicccce/meshstrata/internal/pki"
)

func testPlan(t *testing.T) control.SetupPlan {
	t.Helper()
	id, _ := domain.NewID("node")
	planID, _ := domain.NewID("plan")
	c := control.SetupChoices{Protocol: domain.VLESS, ListenAddress: "127.0.0.1", PoolFirst: 30000, PoolLast: 30003, AdvertiseHost: "127.0.0.1", RealityDestination: "127.0.0.1:32000", ServerNames: []string{"fixture.test"}, DNS: control.SetupDNS{Bootstrap: []string{"127.0.0.1"}, Resolvers: []string{"127.0.0.1"}}, Canary: control.SetupCanary{Host: "127.0.0.1", Port: 32001}, AllowedNextNodes: []domain.ID{}}
	digest, _ := control.ComponentDigest(c)
	return control.SetupPlan{Contract: control.SetupContract, NodeID: id, NodeRevision: 1, Plan: control.Pin{ID: planID, Revision: 1, Digest: digest}, ExpiresAt: time.Now().Add(time.Minute), Choices: c}
}
func TestPolicyPreservesPlanTrustAndProtections(t *testing.T) {
	ca, _, e := pki.GenerateCA(time.Now())
	if e != nil {
		t.Fatal(e)
	}
	dir := t.TempDir()
	path := filepath.Join(dir, "ca.pem")
	if e = os.WriteFile(path, ca.PEM, 0600); e != nil {
		t.Fatal(e)
	}
	o := Options{Controller: "https://127.0.0.1:24001", CAFile: path, CAFingerprint: pki.Fingerprint(ca.Certificate), APIEndpoint: "127.0.0.1:24002", Endpoints: Strings{"127.0.0.1:24003", "127.0.0.1:24004"}, Networks: Strings{"192.0.2.0/24"}, Interfaces: Strings{"protected-tun"}}
	p := testPlan(t)
	cfg, _, e := protectedConfig(context.Background(), o, p)
	if e != nil {
		t.Fatal(e)
	}
	if !bytes.Equal(encoded(cfg.Runtime.Setup.Choices), encoded(p.Choices)) {
		t.Fatal("approved choices changed")
	}
	if len(cfg.Runtime.Provisioning.Topology.ProtectedEndpoints) != 4 || len(cfg.Runtime.Provisioning.Topology.LocalAddresses) == 0 {
		t.Fatal("endpoint/local inventory lost")
	}
	if cfg.Control.CAFile != configDir+"/trust/controller-ca.pem" {
		t.Fatal("A private trust directory required")
	}
	cfg2, _, e := protectedConfig(context.Background(), o, p)
	if e != nil || !bytes.Equal(encoded(cfg), encoded(cfg2)) {
		t.Fatal("identical policy is not stable")
	}
	for _, mutate := range []func(*Options){func(o *Options) { o.CAFingerprint = Hash([]byte("untrusted")) }, func(o *Options) { o.Controller = "http://127.0.0.1:24001" }, func(o *Options) { o.Controller = "https://user:password@127.0.0.1:24001" }, func(o *Options) { o.Controller += "?ca=other" }, func(o *Options) { o.APIEndpoint = "" }, func(o *Options) { o.Endpoints = append(o.Endpoints, "hostname:443") }, func(o *Options) { o.Networks = append(o.Networks, "192.0.2.1/24") }} {
		changed := o
		mutate(&changed)
		if _, _, e := protectedConfig(context.Background(), changed, p); !errors.Is(e, ErrPolicy) {
			t.Fatal("unsafe policy accepted")
		}
	}
}

func TestNewPlanForSameNodeKeepsInstallPolicy(t *testing.T) {
	ca, _, err := pki.GenerateCA(time.Now())
	if err != nil {
		t.Fatal(err)
	}
	path := filepath.Join(t.TempDir(), "ca.pem")
	if err = os.WriteFile(path, ca.PEM, 0600); err != nil {
		t.Fatal(err)
	}
	o := Options{Controller: "https://127.0.0.1:24001", CAFile: path,
		CAFingerprint: pki.Fingerprint(ca.Certificate), APIEndpoint: "127.0.0.1:24002"}
	old := testPlan(t)
	first, _, err := protectedConfig(context.Background(), o, old)
	if err != nil {
		t.Fatal(err)
	}
	next := old
	next.Plan.ID, _ = domain.NewID("setup")
	next.Plan.Revision++
	next.NodeRevision++
	next.ExpiresAt = old.ExpiresAt.Add(time.Minute)
	renewed, _, err := protectedConfig(context.Background(), o, next)
	if err != nil || !bytes.Equal(encoded(first), encoded(renewed)) {
		t.Fatal("new approval for same node/choices changed installed policy", err)
	}
	next.NodeID, _ = domain.NewID("node")
	other, _, err := protectedConfig(context.Background(), o, next)
	if err != nil || first.Runtime.Setup.Material == other.Runtime.Setup.Material {
		t.Fatal("different node reused local material authority", err)
	}
}
func TestSignatureBeforePayloadOrMetadata(t *testing.T) {
	dir := t.TempDir()
	pub, key, _ := ed25519.GenerateKey(rand.Reader)
	der, _ := x509.MarshalPKIXPublicKey(pub)
	pubRaw := pem.EncodeToMemory(&pem.Block{Type: "PUBLIC KEY", Bytes: der})
	pubPath := filepath.Join(dir, "pub.pem")
	os.WriteFile(pubPath, pubRaw, 0600)
	sums := []byte(Hash([]byte("tripwire")) + "  ../../tripwire\n")
	os.WriteFile(filepath.Join(dir, "SHA256SUMS"), sums, 0600)
	os.WriteFile(filepath.Join(dir, "SHA256SUMS.sig"), ed25519.Sign(key, sums), 0600)
	if _, e := Verify(dir, pubPath, Hash(pubRaw)); !errors.Is(e, ErrPackage) {
		t.Fatal("signed arbitrary path accepted")
	}
	os.WriteFile(filepath.Join(dir, "SHA256SUMS.sig"), make([]byte, 64), 0600)
	if _, e := Verify(dir, pubPath, Hash(pubRaw)); !errors.Is(e, ErrPackage) {
		t.Fatal("bad signature accepted")
	}
	if _, e := Verify(dir, pubPath, Hash([]byte("wrong key"))); !errors.Is(e, ErrPackage) {
		t.Fatal("wrong trust pin accepted")
	}
	link := filepath.Join(dir, "pub-link.pem")
	os.Symlink(pubPath, link)
	if _, e := Verify(dir, link, Hash(pubRaw)); !errors.Is(e, ErrPackage) {
		t.Fatal("key symlink accepted")
	}
}
func TestStrictTypedInputRejectsAliasesAndUnknownFields(t *testing.T) {
	p := testPlan(t)
	valid := encoded(setupInput{Contract: control.SetupContract, Plan: p, EnrollmentToken: ""})
	var in setupInput
	if e := control.DecodeSetupJSON(valid, &in); e != nil || !in.Plan.Valid() {
		t.Fatal(e)
	}
	for _, bad := range [][]byte{bytes.Replace(valid, []byte(`"enrollment_token"`), []byte(`"Enrollment_Token"`), 1), bytes.Replace(valid, []byte(`"enrollment_token": ""`), []byte(`"enrollment_token": "", "enrollment_token": "x"`), 1), bytes.Replace(valid, []byte(`"contract":`), []byte(`"script":"rm", "contract":`), 1)} {
		if control.DecodeSetupJSON(bad, &in) == nil {
			t.Fatal("ambiguous input accepted")
		}
	}
}

// A filename collision must never replace data, including a symlink or hardlink.
// Use a root-owned private source-local fixture: /tmp is intentionally excluded
// by the production installer path policy.
func TestPersistentFilesNeverClobber(t *testing.T) {
	dir, e := os.MkdirTemp(".", ".installer-files-")
	if e != nil {
		t.Fatal(e)
	}
	defer os.RemoveAll(dir)
	dir, e = filepath.Abs(dir)
	if e != nil {
		t.Fatal(e)
	}
	uid, gid := os.Geteuid(), os.Getegid()
	path := filepath.Join(dir, "config")
	if e = createFile(path, []byte("approved"), 0600, uid, gid); e != nil {
		t.Fatal(e)
	}
	if e = createFile(path, []byte("changed"), 0600, uid, gid); !errors.Is(e, ErrConflict) {
		t.Fatal("existing bytes overwritten")
	}
	got, _ := os.ReadFile(path)
	if string(got) != "approved" {
		t.Fatal("existing data changed")
	}
	if e = os.Chmod(path, 0644); e != nil {
		t.Fatal(e)
	}
	if e = createFile(path, []byte("approved"), 0600, uid, gid); !errors.Is(e, ErrConflict) {
		t.Fatal("unsafe existing mode adopted")
	}
	os.Chmod(path, 0600)
	link := filepath.Join(dir, "link")
	if e = os.Link(path, link); e != nil {
		t.Fatal(e)
	}
	if e = createFile(path, []byte("approved"), 0600, uid, gid); !errors.Is(e, ErrConflict) {
		t.Fatal("hardlinked data adopted")
	}
	os.Remove(link)
	os.Remove(path)
	os.Symlink("target", path)
	if e = createFile(path, []byte("approved"), 0600, uid, gid); !errors.Is(e, ErrConflict) {
		t.Fatal("symlink overwritten")
	}
	if _, e = os.Stat(filepath.Join(dir, "target")); !errors.Is(e, os.ErrNotExist) {
		t.Fatal("symlink target created")
	}
	owned := filepath.Join(dir, "owned")
	if e = ownedDir(owned, 0755, uid, gid, []byte("intent-A")); e != nil {
		t.Fatal(e)
	}
	if e = ownedDir(owned, 0755, uid, gid, []byte("intent-B")); !errors.Is(e, ErrConflict) {
		t.Fatal("different installation adopted")
	}
	if e = ownedDir(owned, 0755, uid, gid, []byte("intent-A")); e != nil {
		t.Fatal("identical durable intent cannot resume", e)
	}
}
func TestManifestMapsDoNotUseSetupShapeDecoder(t *testing.T) {
	m := Manifest{Contract: "meshstrata.node-package.v1", OS: "linux", Architecture: "amd64", BaseCommit: "base", BuildCommit: "dirty", SourceDigest: "digest", Dirty: true, BuildTime: "time", GoVersion: "go", Version: "version", Files: map[string]string{"meshstrata-agent": "hash"}, MihomoVersion: "version", MihomoSHA256: "hash", Trust: "local key"}
	raw := encoded(m)
	var got Manifest
	if e := decodeManifest(raw, &got); e != nil {
		t.Fatal("valid signed manifest map rejected", e)
	}
	for _, bad := range [][]byte{bytes.Replace(raw, []byte(`"files":`), []byte(`"Files":`), 1), bytes.Replace(raw, []byte(`"dirty": true`), []byte(`"dirty": true, "dirty": false`), 1), bytes.Replace(raw, []byte(`"trust": "local key"`), []byte(`"trust": null`), 1)} {
		if decodeManifest(bad, &got) == nil {
			t.Fatal("ambiguous manifest accepted")
		}
	}
}
