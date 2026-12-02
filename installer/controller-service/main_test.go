package main

import (
	"errors"
	"os"
	"path/filepath"
	"testing"
)

func TestPolicyRejectsUnsafeAndDistinguishesOpenRC(t *testing.T) {
	o := options{Origin: "https://panel.example:8443", Listen: "0.0.0.0:8443", ControlOrigin: "https://control.example:8444", ControlListen: "0.0.0.0:8444", Canary: stringsFlag{"192.0.2.1:443"}}
	p, e := makePolicy(o, "openrc")
	if e != nil || len(p.Names) != 2 {
		t.Fatal(p, e)
	}
	o.Listen = "0.0.0.0:443"
	if _, e = makePolicy(o, "openrc"); e == nil {
		t.Fatal("OpenRC privileged bind accepted")
	}
	if _, e = makePolicy(o, "systemd"); e != nil {
		t.Fatal(e)
	}
	for _, u := range []string{"http://panel.example", "https://u:p@panel.example", "https://panel.example/?proof=secret", "https://panel.example/private"} {
		o.Origin = u
		if _, e = makePolicy(o, "systemd"); e == nil {
			t.Fatal("unsafe origin accepted", u)
		}
	}
}
func TestTLSChainSANKeyAndIndependentPin(t *testing.T) {
	o := options{TLSMode: "local"}
	p := policy{Names: []string{"panel.example"}}
	files, e := newMaterial(o, p)
	if e != nil {
		t.Fatal(e)
	}
	defer func() {
		for _, b := range files {
			clear(b)
		}
	}()
	ca, e := parseCA(files["web-ca.pem"])
	if e != nil {
		t.Fatal(e)
	}
	if _, e = tlsData(files["web-cert.pem"], files["web-key.pem"], files["web-ca.pem"], ca, "panel.example"); e != nil {
		t.Fatal(e)
	}
	if _, e = tlsData(files["web-cert.pem"], files["web-key.pem"], files["web-ca.pem"], ca, "other.example"); e == nil {
		t.Fatal("wrong SAN accepted")
	}
	if _, e = tlsData(files["web-cert.pem"], files["web-key.pem"], files["web-ca.pem"], "wrong", "panel.example"); e == nil {
		t.Fatal("unapproved CA accepted")
	}
	if _, e = tlsData(files["web-cert.pem"], []byte("wrong"), files["web-ca.pem"], ca, "panel.example"); e == nil {
		t.Fatal("wrong key accepted")
	}
}
func TestNoReplaceAndResumePreserveMaterial(t *testing.T) {
	r := t.TempDir()
	os.Chmod(r, 0700)
	dir := filepath.Join(r, "state")
	uid, gid := os.Geteuid(), os.Getegid()
	if e := ownedDir(dir, 0700, uid, gid, []byte("own intent")); e != nil {
		t.Fatal(e)
	}
	key := filepath.Join(dir, "key")
	if e := writeNew(key, []byte("original private identity"), 0600, uid, gid); e != nil {
		t.Fatal(e)
	}
	if e := writeNew(key, []byte("replacement private identity"), 0600, uid, gid); !errors.Is(e, conflict) {
		t.Fatal("identity overwritten", e)
	}
	if e := ownedDir(dir, 0700, uid, gid, []byte("own intent")); e != nil {
		t.Fatal(e)
	}
	if e := ownedDir(dir, 0700, uid, gid, []byte("foreign intent")); !errors.Is(e, conflict) {
		t.Fatal("foreign state adopted", e)
	}
	raw, _ := os.ReadFile(key)
	if string(raw) != "original private identity" {
		t.Fatal("identity changed")
	}
}
func TestSymlinkAndHardlinkDenied(t *testing.T) {
	r := t.TempDir()
	os.Chmod(r, 0700)
	original := filepath.Join(r, "original")
	os.WriteFile(original, []byte("secret"), 0600)
	alias := filepath.Join(r, "alias")
	os.Symlink(original, alias)
	if _, _, e := plain(alias, 1024); e == nil {
		t.Fatal("symlink followed")
	}
	os.Remove(alias)
	os.Link(original, alias)
	if _, _, e := plain(original, 1024); e == nil {
		t.Fatal("hardlinked material accepted")
	}
}
func TestRestrictedAdminFile(t *testing.T) {
	r := t.TempDir()
	os.Chmod(r, 0700)
	p := filepath.Join(r, "admin")
	os.WriteFile(p, []byte(`{"username":"admin","password":"fixture-secret-only"}`), 0600)
	f, _ := os.Open(p)
	if _, e := protectedInput(f, 4096); e != nil {
		t.Fatal(e)
	}
	f.Close()
	os.Chmod(p, 0644)
	f, _ = os.Open(p)
	defer f.Close()
	if _, e := protectedInput(f, 4096); e == nil {
		t.Fatal("public credential input accepted")
	}
}
func TestConfigTracksBothTrustDomains(t *testing.T) {
	p := policy{Origin: "https://panel.example", Listen: "127.0.0.1:8443", ControlOrigin: "https://control.example:8444", ControlListen: "127.0.0.1:8444", Names: []string{"control.example", "panel.example"}, Canary: []string{"192.0.2.1:443"}}
	c := makeConfig(p, etc+"/keys", etc+"/keys/bootstrap.json")
	if c.StateDir == "/var/lib/meshstrata-node" || c.Secure.ControllerURL != p.ControlOrigin || c.Secure.PublicOrigin != p.Origin || c.Secure.WebCAFile == "/etc/meshstrata-node/trust/controller-ca.pem" {
		t.Fatal("roles or CA domains conflated")
	}
	if string(systemdTemplate) == "" || string(openrcTemplate) == "" {
		t.Fatal("missing templates")
	}
}
