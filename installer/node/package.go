// Package node implements the deliberately offline, fixed-path node installer.
package node

import (
	"bytes"
	"crypto/ed25519"
	"crypto/sha256"
	"crypto/x509"
	"encoding/hex"
	"encoding/json"
	"encoding/pem"
	"errors"
	"io"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"syscall"

	"github.com/nicccce/meshstrata/internal/control"
)

var ErrPackage = errors.New("INSTALL_PACKAGE_UNTRUSTED")
var PackageFiles = []string{"install.sh", "meshstrata-installer", "meshstrata-agent", "meshstrata-controller", "mihomo", "meshstrata-node.service", "meshstrata-node.openrc", "manifest.json", "source-files.json", "source.tar.gz", "README.md"}

type Manifest struct {
	Contract      string            `json:"contract"`
	OS            string            `json:"os"`
	Architecture  string            `json:"architecture"`
	BaseCommit    string            `json:"base_commit"`
	BuildCommit   string            `json:"build_commit"`
	SourceDigest  string            `json:"source_digest"`
	Dirty         bool              `json:"dirty"`
	BuildTime     string            `json:"build_time"`
	GoVersion     string            `json:"go_version"`
	Version       string            `json:"version"`
	Files         map[string]string `json:"files"`
	MihomoVersion string            `json:"mihomo_version"`
	MihomoSHA256  string            `json:"mihomo_sha256"`
	Trust         string            `json:"trust"`
}
type Package struct {
	Manifest Manifest
	Files    map[string][]byte
	Digest   string
}

func Hash(b []byte) string { h := sha256.Sum256(b); return hex.EncodeToString(h[:]) }
func plain(path string, max int64) ([]byte, error) {
	f, e := os.OpenFile(path, os.O_RDONLY|syscall.O_NOFOLLOW|syscall.O_NONBLOCK, 0)
	if e != nil {
		return nil, ErrPackage
	}
	defer f.Close()
	s, e := f.Stat()
	if e != nil || !s.Mode().IsRegular() || s.Size() > max {
		return nil, ErrPackage
	}
	b := make([]byte, s.Size())
	_, e = f.ReadAt(b, 0)
	if len(b) == 0 {
		e = nil
	}
	if e != nil {
		return nil, ErrPackage
	}
	return b, nil
}

// Verify authenticates before trusting metadata or executable bytes. Files are
// retained from the verified descriptors; installation never reopens payloads.
func Verify(dir, key, fingerprint string) (*Package, error) {
	if runtime.GOOS != "linux" || runtime.GOARCH != "amd64" {
		return nil, ErrPackage
	}
	pub, e := plain(key, 16384)
	if e != nil || Hash(pub) != fingerprint {
		return nil, ErrPackage
	}
	block, rest := pem.Decode(pub)
	if block == nil || block.Type != "PUBLIC KEY" || len(bytes.TrimSpace(rest)) != 0 {
		return nil, ErrPackage
	}
	pk, e := x509.ParsePKIXPublicKey(block.Bytes)
	if e != nil {
		return nil, ErrPackage
	}
	ed, ok := pk.(ed25519.PublicKey)
	if !ok {
		return nil, ErrPackage
	}
	sums, e := plain(filepath.Join(dir, "SHA256SUMS"), 16384)
	if e != nil {
		return nil, ErrPackage
	}
	sig, e := plain(filepath.Join(dir, "SHA256SUMS.sig"), 64)
	if e != nil || !ed25519.Verify(ed, sums, sig) {
		return nil, ErrPackage
	}
	lines := strings.Split(strings.TrimSuffix(string(sums), "\n"), "\n")
	if len(lines) != len(PackageFiles) {
		return nil, ErrPackage
	}
	p := &Package{Files: map[string][]byte{}, Digest: Hash(sums)}
	for i, name := range PackageFiles {
		fields := strings.Split(lines[i], "  ")
		if len(fields) != 2 || fields[1] != name || len(fields[0]) != 64 {
			return nil, ErrPackage
		}
		b, e := plain(filepath.Join(dir, name), 192<<20)
		if e != nil || Hash(b) != fields[0] {
			return nil, ErrPackage
		}
		p.Files[name] = b
	}
	if decodeManifest(p.Files["manifest.json"], &p.Manifest) != nil {
		return nil, ErrPackage
	}
	m := p.Manifest
	if m.Contract != "meshstrata.node-package.v1" || m.OS != runtime.GOOS || m.Architecture != runtime.GOARCH || len(m.BaseCommit) != 40 || len(m.SourceDigest) != 64 || m.BuildCommit != m.BaseCommit+"+working-tree."+m.SourceDigest[:16] || !m.Dirty || m.MihomoVersion != "v1.19.33" || m.MihomoSHA256 != "19cbe7ba1523a92ed2d0a30716ea093de57db05b7844db23de2b9c21fd7a1afa" || Hash(p.Files["mihomo"]) != m.MihomoSHA256 || Hash(p.Files["source-files.json"]) != m.SourceDigest {
		return nil, ErrPackage
	}
	if len(m.Files) != len(PackageFiles)-1 {
		return nil, ErrPackage
	}
	for _, name := range PackageFiles {
		if name != "manifest.json" && m.Files[name] != Hash(p.Files[name]) {
			return nil, ErrPackage
		}
	}
	var inventory map[string]string
	if json.Unmarshal(p.Files["source-files.json"], &inventory) != nil || len(inventory) == 0 {
		return nil, ErrPackage
	}
	return p, nil
}

func decodeManifest(raw []byte, out *Manifest) error {
	if !control.UniqueJSON(raw) {
		return ErrPackage
	}
	decoder := json.NewDecoder(bytes.NewReader(raw))
	decoder.DisallowUnknownFields()
	if decoder.Decode(out) != nil || decoder.Decode(new(any)) != io.EOF {
		return ErrPackage
	}
	var supplied, canonical map[string]json.RawMessage
	if json.Unmarshal(raw, &supplied) != nil {
		return ErrPackage
	}
	b, _ := json.Marshal(out)
	_ = json.Unmarshal(b, &canonical)
	if len(supplied) != len(canonical) {
		return ErrPackage
	}
	for k := range canonical {
		value, ok := supplied[k]
		if !ok || bytes.Equal(bytes.TrimSpace(value), []byte("null")) {
			return ErrPackage
		}
	}
	if out.Trust == "" || out.Version == "" || out.GoVersion == "" || out.BuildTime == "" {
		return ErrPackage
	}
	return nil
}
