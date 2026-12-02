// Local RC role dispatcher. Standard library only; no host installer or updater.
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
	"flag"
	"fmt"
	"io"
	"os"
	"os/exec"
	"os/signal"
	"path/filepath"
	"runtime"
	"sort"
	"strings"
	"syscall"
)

const nodeKey = "19b1d268fa2017621979f476748e920e37b4ef140fdddfa5d0a13bf612a77189"
const nodeSums = "4e67a96dcff1982981bc3a56052bc87b0b6695e4587fc569a5a3ebcd34dd6918"
const originalRecoveryKey = "2abe9c72c7ac5ff86396615530beb20e6026efa21acbb32e573ac06efd5176b8"
const controllerSHA = "6c0d9f2a0224e869ac4c5c4b91e8804bfaf58542732267bd8ae76e9537d9f016"

var bad = errors.New("RC_UNTRUSTED_OR_ROLE_MISMATCH")

type index struct {
	Contract string            `json:"contract"`
	Status   string            `json:"status"`
	Files    map[string]string `json:"files"`
	Pins     map[string]string `json:"pins"`
	Roles    map[string]string `json:"roles"`
}

func hash(b []byte) string { v := sha256.Sum256(b); return hex.EncodeToString(v[:]) }
func valid(n string) bool {
	return n != "" && !strings.ContainsAny(n, "\n\r\\\x00") && !filepath.IsAbs(n) && filepath.ToSlash(filepath.Clean(n)) == n && n != ".." && !strings.HasPrefix(n, "../")
}
func read(p string) ([]byte, error) {
	f, e := os.OpenFile(p, os.O_RDONLY|syscall.O_NOFOLLOW|syscall.O_NONBLOCK, 0)
	if e != nil {
		return nil, bad
	}
	defer f.Close()
	s, e := f.Stat()
	if e != nil || !s.Mode().IsRegular() || s.Size() > 256<<20 {
		return nil, bad
	}
	return io.ReadAll(io.LimitReader(f, 256<<20+1))
}

// Hash large immutable payloads in bounded memory, including preserved archives.
func fileHash(path string) (string, error) {
	f, e := os.OpenFile(path, os.O_RDONLY|syscall.O_NOFOLLOW|syscall.O_NONBLOCK, 0)
	if e != nil {
		return "", bad
	}
	defer f.Close()
	st, e := f.Stat()
	if e != nil || !st.Mode().IsRegular() || st.Size() > 256<<20 {
		return "", bad
	}
	h := sha256.New()
	n, e := io.CopyBuffer(h, io.LimitReader(f, 256<<20+1), make([]byte, 32768))
	if e != nil || n != st.Size() {
		return "", bad
	}
	return hex.EncodeToString(h.Sum(nil)), nil
}
func privateTree(root string) error {
	for p := root; ; p = filepath.Dir(p) {
		s, e := os.Lstat(p)
		if e != nil || !s.IsDir() || s.Mode()&os.ModeSymlink != 0 {
			return bad
		}
		u := int(s.Sys().(*syscall.Stat_t).Uid)
		if u != 0 && u != os.Geteuid() {
			return bad
		}
		if s.Mode().Perm()&0022 != 0 && !(s.Mode()&os.ModeSticky != 0 && u == 0 && p != root) {
			return bad
		}
		if p == "/" {
			break
		}
	}
	return nil
}
func signature(root, key, pin string) ([]byte, error) {
	pub, e := read(key)
	if e != nil || hash(pub) != pin {
		return nil, bad
	}
	block, rest := pem.Decode(pub)
	if block == nil || block.Type != "PUBLIC KEY" || len(bytes.TrimSpace(rest)) != 0 {
		return nil, bad
	}
	pk, e := x509.ParsePKIXPublicKey(block.Bytes)
	if e != nil {
		return nil, bad
	}
	ed, ok := pk.(ed25519.PublicKey)
	if !ok {
		return nil, bad
	}
	sums, e := read(filepath.Join(root, "SHA256SUMS"))
	if e != nil {
		return nil, bad
	}
	sig, e := read(filepath.Join(root, "SHA256SUMS.sig"))
	if e != nil || !ed25519.Verify(ed, sums, sig) {
		return nil, bad
	}
	return sums, nil
}
func checkSums(root string, sums []byte) (map[string]string, error) {
	if !bytes.HasSuffix(sums, []byte("\n")) {
		return nil, bad
	}
	out := map[string]string{}
	for _, line := range strings.Split(strings.TrimSuffix(string(sums), "\n"), "\n") {
		f := strings.Split(line, "  ")
		if len(f) != 2 || len(f[0]) != 64 || !valid(f[1]) || out[f[1]] != "" {
			return nil, bad
		}
		digest, e := fileHash(filepath.Join(root, f[1]))
		if e != nil || digest != f[0] {
			return nil, bad
		}
		out[f[1]] = f[0]
	}
	return out, nil
}
func manifest(root, contract string) error {
	b, e := read(filepath.Join(root, "manifest.json"))
	if e != nil {
		return e
	}
	var m struct {
		Contract string            `json:"contract"`
		Files    map[string]string `json:"files"`
	}
	if json.Unmarshal(b, &m) != nil || m.Contract != contract {
		return bad
	}
	for n, h := range m.Files {
		if !valid(n) {
			return bad
		}
		digest, e := fileHash(filepath.Join(root, n))
		if e != nil || digest != h {
			return bad
		}
	}
	return nil
}
func verify(root, key, pin string) (index, error) {
	var idx index
	if runtime.GOOS != "linux" || runtime.GOARCH != "amd64" || privateTree(root) != nil {
		return idx, bad
	}
	sums, e := signature(root, key, pin)
	if e != nil {
		return idx, e
	}
	files, e := checkSums(root, sums)
	if e != nil {
		return idx, e
	}
	b, e := read(filepath.Join(root, "RC.json"))
	if e != nil || json.Unmarshal(b, &idx) != nil || idx.Contract != "meshstrata.local-rc.v1" || idx.Status != "local_rc" {
		return idx, bad
	}
	if len(files) != len(idx.Files)+1 {
		return idx, bad
	}
	for n, h := range idx.Files {
		if files[n] != h {
			return idx, bad
		}
	}
	// Every file, including complete original subpackages, is covered by outer signature.
	e = filepath.WalkDir(root, func(p string, d os.DirEntry, e error) error {
		if e != nil {
			return bad
		}
		n, _ := filepath.Rel(root, p)
		n = filepath.ToSlash(n)
		if n == "." {
			return nil
		}
		if d.IsDir() {
			s, e := d.Info()
			if e != nil || s.Mode().Perm()&0022 != 0 {
				return bad
			}
			return nil
		}
		if n == "SHA256SUMS" || n == "SHA256SUMS.sig" {
			return nil
		}
		if files[n] == "" {
			return bad
		}
		return nil
	})
	if e != nil {
		return idx, e
	}
	for _, r := range []struct{ dir, pin, contract string }{{"roles/node", nodeKey, "meshstrata.node-package.v1"}, {"inputs/original-recovery", originalRecoveryKey, "meshstrata.recovery-tool.v1"}, {"roles/recovery", idx.Pins["composite_recovery_key_sha256"], "meshstrata.recovery-tool.v1"}} {
		dir := filepath.Join(root, r.dir)
		s, e := signature(dir, filepath.Join(dir, "review-key.pub"), r.pin)
		if e != nil {
			return idx, e
		}
		if _, e = checkSums(dir, s); e != nil {
			return idx, e
		}
		if manifest(dir, r.contract) != nil {
			return idx, bad
		}
		if r.dir == "roles/node" && hash(s) != nodeSums {
			return idx, bad
		}
	}
	if files["roles/controller/meshstrata-controller"] != controllerSHA || idx.Pins["controller_sha256"] != controllerSHA || idx.Pins["node_sha256sums_sha256"] != nodeSums {
		return idx, bad
	}
	fm, e := read(filepath.Join(root, "roles/controller/frontend-manifest.json"))
	var inv map[string]string
	if e != nil || json.Unmarshal(fm, &inv) != nil {
		return idx, bad
	}
	for n, h := range inv {
		if !valid(n) {
			return idx, bad
		}
		digest, e := fileHash(filepath.Join(root, "roles/controller/frontend", n))
		if e != nil || digest != h {
			return idx, bad
		}
	}
	expected := map[string]string{"controller": "roles/controller/meshstrata-controller", "agent": "roles/node/meshstrata-agent", "installer": "roles/node/meshstrata-installer", "recovery": "roles/recovery/meshstrata-recovery"}
	for r, p := range expected {
		if idx.Roles[r] != p {
			return idx, bad
		}
	}
	return idx, nil
}
func blocked(args []string, flags ...string) bool {
	for _, a := range args {
		for _, f := range flags {
			if a == f || strings.HasPrefix(a, f+"=") || a == "-"+f || strings.HasPrefix(a, "-"+f+"=") {
				return true
			}
		}
	}
	return false
}
func dispatch(root string, idx index, role string, args []string) int {
	rel, ok := idx.Roles[role]
	if !ok {
		fmt.Fprintln(os.Stderr, "usage: verify | controller <action> | agent <action> | installer [flags] | recovery <action>")
		return 2
	}
	if role == "installer" {
		if blocked(args, "-bundle", "-trust-key", "-trust-key-sha256", "-installer-sha256") {
			fmt.Fprintln(os.Stderr, bad)
			return 2
		}
		dir := filepath.Join(root, "roles/node")
		args = append([]string{"--bundle", dir, "--trust-key", filepath.Join(dir, "review-key.pub"), "--trust-key-sha256", nodeKey, "--installer-sha256", idx.Files[rel]}, args...)
	}
	if role == "recovery" && len(args) > 0 && (args[0] == "backup" || args[0] == "restore") {
		if blocked(args[1:], "-release-dir", "-trust-key", "-trust-key-sha256", "-controller-binary", "-controller-sha256") {
			fmt.Fprintln(os.Stderr, bad)
			return 2
		}
		dir := filepath.Join(root, "roles/node")
		args = append(args, "-release-dir", dir, "-trust-key", filepath.Join(dir, "review-key.pub"), "-trust-key-sha256", nodeKey, "-controller-binary", filepath.Join(root, idx.Roles["controller"]), "-controller-sha256", controllerSHA)
	}
	// Execute an independently rehashed copy, never a mutable/reopened source binary.
	b, e := read(filepath.Join(root, rel))
	if e != nil || hash(b) != idx.Files[rel] {
		fmt.Fprintln(os.Stderr, bad)
		return 1
	}
	temp, e := os.MkdirTemp("/tmp", "meshstrata-rc-exec-")
	if e != nil {
		return 1
	}
	defer os.RemoveAll(temp)
	exe := filepath.Join(temp, filepath.Base(rel))
	if os.WriteFile(exe, b, 0700) != nil {
		return 1
	}
	clear(b)
	cmd := exec.Command(exe, args...)
	cmd.Stdin = os.Stdin
	cmd.Stdout = os.Stdout
	cmd.Stderr = os.Stderr
	cmd.Env = os.Environ()
	signals := make(chan os.Signal, 4)
	signal.Notify(signals, syscall.SIGTERM, os.Interrupt, syscall.SIGHUP)
	defer signal.Stop(signals)
	if e = cmd.Start(); e != nil {
		return 1
	}
	done := make(chan struct{})
	go func() {
		for {
			select {
			case s := <-signals:
				_ = cmd.Process.Signal(s)
			case <-done:
				return
			}
		}
	}()
	e = cmd.Wait()
	close(done)
	signal.Stop(signals)
	if e == nil {
		return 0
	}
	if x, ok := e.(*exec.ExitError); ok {
		return x.ExitCode()
	}
	return 1
}
func main() {
	runtime.GOMAXPROCS(2)
	syscall.Umask(0077)
	f := flag.NewFlagSet("meshstrata-rc", flag.ContinueOnError)
	root := f.String("root", "", "unpacked trusted RC directory")
	key := f.String("trust-key", "", "independently approved RC public key file")
	pin := f.String("trust-key-sha256", "", "approved RC public key file SHA256")
	if f.Parse(os.Args[1:]) != nil {
		os.Exit(2)
	}
	abs, e := filepath.Abs(*root)
	if e != nil || *root == "" {
		os.Exit(2)
	}
	idx, e := verify(abs, *key, *pin)
	if e != nil {
		fmt.Fprintln(os.Stderr, bad)
		os.Exit(1)
	}
	args := f.Args()
	if len(args) == 1 && args[0] == "verify" {
		names := []string{}
		for r := range idx.Roles {
			names = append(names, r)
		}
		sort.Strings(names)
		_ = json.NewEncoder(os.Stdout).Encode(map[string]any{"status": "local_rc_verified", "roles": names, "controller_sha256": controllerSHA, "node_sha256sums_sha256": nodeSums, "files": len(idx.Files)})
		return
	}
	if len(args) == 0 {
		os.Exit(2)
	}
	os.Exit(dispatch(abs, idx, args[0], args[1:]))
}
