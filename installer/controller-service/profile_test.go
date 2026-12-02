package main

import (
	"crypto/ed25519"
	"crypto/rand"
	"crypto/x509"
	"encoding/pem"
	"os"
	"path/filepath"
	"testing"
)

func TestFixedRoleRequiresExactSignedIndexAndSafePayload(t *testing.T) {
	dir := t.TempDir()
	pub, priv, err := ed25519.GenerateKey(rand.Reader)
	if err != nil {
		t.Fatal(err)
	}
	der, err := x509.MarshalPKIXPublicKey(pub)
	if err != nil {
		t.Fatal(err)
	}
	key := pem.EncodeToMemory(&pem.Block{Type: "PUBLIC KEY", Bytes: der})
	write := func(name string, data []byte) {
		t.Helper()
		if err := os.WriteFile(filepath.Join(dir, name), data, 0600); err != nil {
			t.Fatal(err)
		}
	}
	write("key.pub", key)
	write("payload", []byte("approved exact role bytes"))
	sums := []byte(hash([]byte("approved exact role bytes")) + "  payload\n")
	write("SHA256SUMS", sums)
	write("SHA256SUMS.sig", ed25519.Sign(priv, sums))
	verify := func(pin, index string) error {
		_, err := fixedRole(dir, filepath.Join(dir, "key.pub"), pin, hash(key), index)
		return err
	}
	if err := verify(hash(key), hash(sums)); err != nil {
		t.Fatal(err)
	}
	if err := verify("wrong fingerprint", hash(sums)); err == nil {
		t.Fatal("unapproved key accepted")
	}
	write("payload", []byte("changed role"))
	if err := verify(hash(key), hash(sums)); err == nil {
		t.Fatal("changed payload accepted")
	}
	write("payload", []byte("approved exact role bytes"))
	other := []byte(hash([]byte("changed role")) + "  payload\n")
	write("SHA256SUMS", other)
	write("SHA256SUMS.sig", ed25519.Sign(priv, other))
	if err := verify(hash(key), hash(sums)); err == nil {
		t.Fatal("another valid signature expanded profile")
	}
	write("SHA256SUMS", sums)
	write("SHA256SUMS.sig", ed25519.Sign(priv, sums))
	if err := os.Rename(filepath.Join(dir, "payload"), filepath.Join(dir, "real")); err != nil {
		t.Fatal(err)
	}
	if err := os.Symlink("real", filepath.Join(dir, "payload")); err != nil {
		t.Fatal(err)
	}
	if err := verify(hash(key), hash(sums)); err == nil {
		t.Fatal("symlink payload accepted")
	}
	if err := os.Remove(filepath.Join(dir, "payload")); err != nil {
		t.Fatal(err)
	}
	if err := os.Link(filepath.Join(dir, "real"), filepath.Join(dir, "payload")); err != nil {
		t.Fatal(err)
	}
	if err := verify(hash(key), hash(sums)); err == nil {
		t.Fatal("hardlink payload accepted")
	}
}
