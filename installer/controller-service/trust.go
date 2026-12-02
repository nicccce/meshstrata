package main

import (
	"bytes"
	"crypto/ed25519"
	"crypto/sha256"
	"crypto/x509"
	"encoding/hex"
	"encoding/json"
	"encoding/pem"
	"errors"
	product "github.com/nicccce/meshstrata/installer/node"
	"os"
	"path/filepath"
	"strings"
)

const productKey = "9f76c35df648cd579e126ca5ec32bb39aeeb18c14d0c856258588b5c0e2e2678"
const productDigest = "7babec439ec1add1fcf2f41645e91f41bfbdb9bb5ce6ea97cfd96d8b10a94e29"
const baseControllerHash = "50ca5ce879dd97964b1e47d878d32aad7c84d8c8c0935f0f89577528be11b0aa"
const controllerHash = "ec73363b491a4d4817489138148d147e4a5ca6ffad6de617d9e5168fca56d4d0"

var untrusted = errors.New("B17_PACKAGE_UNTRUSTED")

func hash(b []byte) string { x := sha256.Sum256(b); return hex.EncodeToString(x[:]) }

var addonNames = []string{"controller-service.sh", "meshstrata-service", "meshstrata-controller.service", "meshstrata-controller.openrc", "入口说明.md", "source.tar.gz", "source-files.json", "manifest.json"}

func verifyAddon(o options) (map[string][]byte, string, error) {
	pub, _, e := plain(o.AddonKey, 16384)
	if e != nil || hash(pub) != o.AddonSHA {
		return nil, "", untrusted
	}
	block, rest := pem.Decode(pub)
	if block == nil || block.Type != "PUBLIC KEY" || len(bytes.TrimSpace(rest)) != 0 {
		return nil, "", untrusted
	}
	pk, e := x509.ParsePKIXPublicKey(block.Bytes)
	if e != nil {
		return nil, "", untrusted
	}
	ed, ok := pk.(ed25519.PublicKey)
	if !ok {
		return nil, "", untrusted
	}
	sums, _, e := plain(filepath.Join(o.Addon, "SHA256SUMS"), 16384)
	if e != nil {
		return nil, "", untrusted
	}
	sig, _, e := plain(filepath.Join(o.Addon, "SHA256SUMS.sig"), 64)
	if e != nil || !ed25519.Verify(ed, sums, sig) {
		return nil, "", untrusted
	}
	lines := strings.Split(strings.TrimSuffix(string(sums), "\n"), "\n")
	if len(lines) != len(addonNames) {
		return nil, "", untrusted
	}
	files := map[string][]byte{}
	for i, n := range addonNames {
		f := strings.Split(lines[i], "  ")
		if len(f) != 2 || f[1] != n {
			return nil, "", untrusted
		}
		b, _, e := plain(filepath.Join(o.Addon, n), 32<<20)
		if e != nil || hash(b) != f[0] {
			return nil, "", untrusted
		}
		files[n] = b
	}
	executable, e := os.Executable()
	if e != nil {
		return nil, "", untrusted
	}
	self, _, e := plain(executable, 32<<20)
	if e != nil || hash(self) != hash(files["meshstrata-service"]) {
		return nil, "", untrusted
	}
	var m struct{ Contract, ProductDigest, ControllerSHA256, ControllerDeltaSumsSHA256, RecoverySumsSHA256 string }
	if json.Unmarshal(files["manifest.json"], &m) != nil || m.Contract != "meshstrata.controller-egress-service.v1" || m.ProductDigest != productDigest || m.ControllerSHA256 != controllerHash || m.ControllerDeltaSumsSHA256 != deltaSums || m.RecoverySumsSHA256 != recoverySums || !bytes.Equal(files["meshstrata-controller.service"], systemdTemplate) || !bytes.Equal(files["meshstrata-controller.openrc"], openrcTemplate) {
		return nil, "", untrusted
	}
	return files, hash(sums), nil
}
func verifyProduct(o options) (*product.Package, error) {
	if o.ProductSHA != productKey {
		return nil, untrusted
	}
	p, e := product.Verify(o.Product, o.ProductKey, o.ProductSHA)
	if e != nil || p.Digest != productDigest || hash(p.Files["meshstrata-controller"]) != baseControllerHash {
		return nil, untrusted
	}
	return p, nil
}
