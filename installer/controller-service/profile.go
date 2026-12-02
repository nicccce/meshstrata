package main

import (
	"bytes"
	"context"
	"crypto/ed25519"
	"crypto/x509"
	"encoding/json"
	"encoding/pem"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
)

const deltaKey = "d3c3ca788f1da85dfbf1c15eca6f136527c78a2ae948f076310464acfb1f0781"
const deltaSums = "a53228cfea91e3b00c4e4f2d57dff5716f6b55f80558567bb3b1d6111d1be6ce"
const deltaManifest = "e5319a49f9d2d7c55471e7ca06ffc4180d4f901f65f6acda9e7e612d2e549f2b"
const recoverySums = "d166c2f72880353fc962b1f3af63b11ceae0783d99631d1c3725e34054169487"
const recoveryHash = "e3eeefac70b1e6ebb73c1441c8da071751d01816f7fedd70f76bd8a21a2dcc21"

// Both the signing key AND the entire signed index are fixed, so another valid
// signature under the same local key cannot authorize a different product role.
func fixedRole(dir, keyPath, approvedKey, requiredKey, sumsHash string) (map[string][]byte, error) {
	if approvedKey != requiredKey {
		return nil, untrusted
	}
	pub, _, err := plain(keyPath, 16384)
	if err != nil || hash(pub) != requiredKey {
		return nil, untrusted
	}
	block, rest := pem.Decode(pub)
	if block == nil || block.Type != "PUBLIC KEY" || len(bytes.TrimSpace(rest)) != 0 {
		return nil, untrusted
	}
	pk, err := x509.ParsePKIXPublicKey(block.Bytes)
	if err != nil {
		return nil, untrusted
	}
	ed, ok := pk.(ed25519.PublicKey)
	if !ok {
		return nil, untrusted
	}
	sums, _, err := plain(filepath.Join(dir, "SHA256SUMS"), 16384)
	if err != nil || hash(sums) != sumsHash {
		return nil, untrusted
	}
	sig, _, err := plain(filepath.Join(dir, "SHA256SUMS.sig"), 64)
	if err != nil || !ed25519.Verify(ed, sums, sig) {
		return nil, untrusted
	}
	files := map[string][]byte{}
	for _, line := range strings.Split(strings.TrimSuffix(string(sums), "\n"), "\n") {
		fields := strings.Split(line, "  ")
		if len(fields) != 2 || len(fields[0]) != 64 || fields[1] == "." || filepath.IsAbs(fields[1]) || filepath.Clean(fields[1]) != fields[1] || strings.HasPrefix(fields[1], "../") || files[fields[1]] != nil {
			return nil, untrusted
		}
		data, _, err := plain(filepath.Join(dir, fields[1]), 64<<20)
		if err != nil || hash(data) != fields[0] {
			return nil, untrusted
		}
		files[fields[1]] = data
	}
	return files, nil
}

func verifyController(o options) ([]byte, error) {
	files, err := fixedRole(o.Delta, o.DeltaKey, o.DeltaSHA, deltaKey, deltaSums)
	if err != nil || hash(files["manifest.json"]) != deltaManifest || hash(files["meshstrata-controller"]) != controllerHash {
		return nil, untrusted
	}
	return files["meshstrata-controller"], nil
}

func verifyRecovery(o options) ([]byte, error) {
	files, err := fixedRole(o.RecoveryDir, o.RecoveryKey, o.RecoverySHA, productKey, recoverySums)
	if err != nil || hash(files["meshstrata-recovery"]) != recoveryHash {
		return nil, untrusted
	}
	var m struct {
		Contract string `json:"contract"`
		Tested   string `json:"tested_input_release_sha256"`
	}
	if json.Unmarshal(files["manifest.json"], &m) != nil || m.Contract != "meshstrata.recovery-tool.v1" || m.Tested != productDigest {
		return nil, untrusted
	}
	return files["meshstrata-recovery"], nil
}

// B18 receives a fixed product/profile, never a caller-supplied executable hash.
// It retains its own locks, WAL snapshot, encrypted archive, empty-target atomic
// restore, ownership checks and snapshot-boundary acknowledgements.
func recoveryAction(ctx context.Context, o options, action, addonDigest string, controller, recovery []byte) error {
	if action == "backup" {
		m, s, mark, err := load()
		if err != nil || m.Product != productDigest || m.Addon != addonDigest || len(s.PendingConfig) != 0 {
			return conflict
		}
		if err = installed(s, mark); err != nil {
			return err
		}
		if _, err = cfgOwned(&s); err != nil {
			return err
		}
	}
	dir, err := os.MkdirTemp("/tmp", "meshstrata-egress-profile-")
	if err != nil {
		return err
	}
	defer os.RemoveAll(dir)
	controllerPath, recoveryPath := filepath.Join(dir, "controller"), filepath.Join(dir, "recovery")
	if err = os.WriteFile(controllerPath, controller, 0700); err != nil {
		return err
	}
	if err = os.WriteFile(recoveryPath, recovery, 0700); err != nil {
		return err
	}
	args := []string{action}
	if action == "recovery-keygen" {
		args = []string{"keygen", "-output", o.BackupOutput}
	} else {
		args = append(args, "-release-dir", o.Product, "-trust-key", o.ProductKey, "-trust-key-sha256", productKey,
			"-controller-binary", controllerPath, "-controller-sha256", controllerHash, "-key-file", o.BackupKey)
		if action == "backup" {
			args = append(args, "-config", cfgPath, "-output", o.BackupOutput)
			for _, cfg := range o.AgentConfigs {
				args = append(args, "-agent-config", cfg)
			}
			if o.Stopped {
				args = append(args, "-ack-services-stopped")
			}
		} else {
			args = append(args, "-input", o.BackupInput, "-target", o.RestoreTarget)
			if o.SnapshotBoundary {
				args = append(args, "-ack-snapshot-boundary")
			}
			if o.OriginalNodePaths {
				args = append(args, "-ack-original-node-paths")
			}
		}
	}
	cmd := exec.CommandContext(ctx, recoveryPath, args...)
	cmd.Stdin, cmd.Stdout, cmd.Stderr = os.Stdin, os.Stdout, os.Stderr
	cmd.Env = []string{"PATH=/usr/sbin:/usr/bin:/sbin:/bin", "LANG=C"}
	return cmd.Run()
}
