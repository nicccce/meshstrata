// Core offline upgrade: fixed signed RC4 Node -> B16 Node; no state rewind.
package main

import (
	"bytes"
	"context"
	"crypto/ed25519"
	"crypto/sha256"
	"crypto/x509"
	"encoding/hex"
	"encoding/json"
	"encoding/pem"
	"errors"
	"flag"
	"fmt"
	"golang.org/x/sys/unix"
	"io"
	"io/fs"
	"os"
	"os/exec"
	"os/signal"
	"os/user"
	"path/filepath"
	"runtime"
	"strconv"
	"strings"
	"syscall"
	"time"
)

const contract = "meshstrata.node-upgrade.rc4-b16.go1"
const etc = "/etc/meshstrata-node"
const bin = "/opt/meshstrata-node"
const state = "/var/lib/meshstrata-node"
const mark = ".meshstrata-installer"
const attr = "user.meshstrata.node-install"
const config = etc + "/agent.json"
const journalDir = etc + "/.core-upgrade"
const journalPath = journalDir + "/transaction.json"

var ctx context.Context
var core = []string{"identity/management-identity.json", "setup/material.json", "runtime/checkpoint.key", "runtime/api.key", "runtime/checkpoint/checkpoint.aead", "runtime/checkpoint/initialized.aead"}

type profile struct{ Key, Verifier, Manifest, Product, Agent string }

var profiles = map[string]profile{
	"old": {"f7da1267d018ab00eb634d602c094e7b8ca5c04f3a757f53f98996422efafc5b", "9edf996149c476cdea28da9e0197d3f539eeec469d12502dcc82f3803eae83f5", "0d703eb2057846556b5d571b36c8c4882eba8f3af7ea335633238c685290161d", "4e67a96dcff1982981bc3a56052bc87b0b6695e4587fc569a5a3ebcd34dd6918", "5c63723bab2d9fa8f639786711759314a9a1fe85ecd4a1803fc87dcac05ba6c2"},
	"new": {"9f76c35df648cd579e126ca5ec32bb39aeeb18c14d0c856258588b5c0e2e2678", "01c71833067fc3e2953be82460600c0e3e01bedf81d81bde2ac7ee16a0bbbcf2", "9058f8cc8fe327024ce89a2feab8818e516de2e7b0b1bb527834f2e83b89697f", "7babec439ec1add1fcf2f41645e91f41bfbdb9bb5ce6ea97cfd96d8b10a94e29", "18e89436d9576c73edd49615532cd08f3fc3073028d28e3ee8a2b88606981e87"},
}

func need(ok bool, s string) {
	if !ok {
		panic(errors.New(s))
	}
}
func must(e error) {
	if e != nil {
		panic(e)
	}
}
func hash(b []byte) string { x := sha256.Sum256(b); return hex.EncodeToString(x[:]) }
func encode(v any) []byte  { b, e := json.MarshalIndent(v, "", "  "); must(e); return append(b, '\n') }
func decode(b []byte, v any) {
	need(uniqueJSON(b), "DUPLICATE_OR_INVALID_JSON")
	must(json.Unmarshal(b, v))
}
func uniqueJSON(b []byte) bool {
	d := json.NewDecoder(bytes.NewReader(b))
	var value func() error
	value = func() error {
		t, e := d.Token()
		if e != nil {
			return e
		}
		if x, ok := t.(json.Delim); ok {
			switch x {
			case '{':
				seen := map[string]bool{}
				for d.More() {
					k, e := d.Token()
					if e != nil {
						return e
					}
					s, ok := k.(string)
					if !ok || seen[s] {
						return errors.New("duplicate")
					}
					seen[s] = true
					if e = value(); e != nil {
						return e
					}
				}
				_, e = d.Token()
				return e
			case '[':
				for d.More() {
					if e = value(); e != nil {
						return e
					}
				}
				_, e = d.Token()
				return e
			default:
				return errors.New("invalid")
			}
		}
		return nil
	}
	if value() != nil {
		return false
	}
	_, e := d.Token()
	return e == io.EOF
}
func info(p string) os.FileInfo { s, e := os.Lstat(p); must(e); return s }
func exists(p string) bool      { _, e := os.Lstat(p); return !errors.Is(e, os.ErrNotExist) }
func ancestors(p string) {
	p, e := filepath.Abs(p)
	must(e)
	for q := filepath.Dir(p); ; q = filepath.Dir(q) {
		s := info(q)
		st := s.Sys().(*syscall.Stat_t)
		need(s.IsDir() && st.Uid == 0 && s.Mode().Perm()&0022 == 0, "UNSAFE_ANCESTOR "+q)
		if q == "/" {
			break
		}
	}
}
func read(p string, uid, gid int, mode fs.FileMode, max int64) []byte {
	s := info(p)
	st := s.Sys().(*syscall.Stat_t)
	need(s.Mode().IsRegular() && st.Nlink == 1 && s.Mode().Perm()&0022 == 0, "UNSAFE_FILE "+p)
	if uid >= 0 {
		need(st.Uid == uint32(uid), "FOREIGN_OWNER "+p)
	}
	if gid >= 0 {
		need(st.Gid == uint32(gid), "FOREIGN_GROUP "+p)
	}
	if mode != 0 {
		need(s.Mode().Perm() == mode, "WRONG_MODE "+p)
	}
	need(s.Size() <= max, "FILE_TOO_LARGE "+p)
	fd, e := unix.Open(p, unix.O_RDONLY|unix.O_NOFOLLOW|unix.O_CLOEXEC, 0)
	must(e)
	f := os.NewFile(uintptr(fd), p)
	defer f.Close()
	t, e := f.Stat()
	must(e)
	need(os.SameFile(s, t), "FILE_CHANGED "+p)
	b, e := io.ReadAll(io.LimitReader(f, max+1))
	must(e)
	need(int64(len(b)) <= max, "FILE_TOO_LARGE")
	return b
}

// osReleaseAt is the sole exception for the standard distro identity link.
// Never use it for managed payloads, install intents, configuration or secrets.
func osReleaseAt(root string) []byte {
	p := filepath.Join(root, "etc/os-release")
	ancestors(p)
	s := info(p)
	if s.Mode()&os.ModeSymlink != 0 {
		st := s.Sys().(*syscall.Stat_t)
		need(st.Uid == 0 && st.Gid == 0, "FOREIGN_OS_RELEASE_LINK")
		link, e := os.Readlink(p)
		must(e)
		need(link == "../usr/lib/os-release" || link == "/usr/lib/os-release", "OS_RELEASE_LINK_UNSUPPORTED")
		target := filepath.Join(root, "usr/lib/os-release")
		ancestors(target)
		// O_NOFOLLOW and the unchanged read helper reject chained links, writable
		// targets, wrong owners/groups, hardlinks and special files.
		return read(target, 0, 0, 0, 65536)
	}
	return read(p, 0, 0, 0, 65536)
}

func checkNodeGroups(raw []byte, primaryGID string) {
	need(uniqueGroupIdentity(raw, primaryGID), "UNEXPECTED_GROUP_MEMBERSHIP")
}
func uniqueGroupIdentity(raw []byte, primaryGID string) bool {
	primary, err := strconv.ParseUint(primaryGID, 10, 32)
	if err != nil || primary == 0 {
		return false
	}
	count := 0
	for _, line := range strings.Split(string(raw), "\n") {
		f := strings.Split(line, ":")
		if len(f) != 4 {
			continue
		}
		if f[0] == "meshstrata-node" {
			count++
			if f[2] != primaryGID || (f[3] != "" && f[3] != "meshstrata-node") {
				return false
			}
		} else {
			// An aliased primary GID admits another group identity even without a
			// supplementary member list. It is not the installer's dedicated group.
			other, err := strconv.ParseUint(f[2], 10, 32)
			if err == nil && other == primary {
				return false
			}
			for _, n := range strings.Split(f[3], ",") {
				if n == "meshstrata-node" {
					return false
				}
			}
		}
	}
	return count == 1
}

func plain(p string) []byte { return read(p, -1, -1, 0, 256<<20) }
func sha(p string) string   { return hash(plain(p)) }
func syncDir(p string)      { f, e := os.Open(p); must(e); defer f.Close(); must(f.Sync()) }
func directory(p string, uid, gid int, mode fs.FileMode, create bool) {
	ancestors(p)
	if create && !exists(p) {
		must(os.Mkdir(p, mode))
		must(os.Chown(p, uid, gid))
		must(os.Chmod(p, mode))
		syncDir(filepath.Dir(p))
	}
	s := info(p)
	st := s.Sys().(*syscall.Stat_t)
	need(s.IsDir() && st.Uid == uint32(uid) && st.Gid == uint32(gid) && s.Mode().Perm() == mode, "UNSAFE_DIRECTORY "+p)
}
func atomic(p string, b []byte, uid, gid int, mode fs.FileMode) {
	if ctx != nil {
		must(ctx.Err())
	}
	f, e := os.CreateTemp(filepath.Dir(p), ".core-upgrade-")
	must(e)
	tmp := f.Name()
	defer os.Remove(tmp)
	defer f.Close()
	must(f.Chown(uid, gid))
	must(f.Chmod(mode))
	_, e = f.Write(b)
	must(e)
	must(f.Sync())
	must(f.Close())
	must(os.Rename(tmp, p))
	syncDir(filepath.Dir(p))
}
func attempt(f func()) (err error) {
	defer func() {
		if x := recover(); x != nil {
			if e, ok := x.(error); ok {
				err = e
			} else {
				err = fmt.Errorf("%v", x)
			}
		}
	}()
	f()
	return
}
func run(args []string, uid, gid int, check bool, timeout time.Duration) []byte {
	cctx, cancel := context.WithTimeout(ctx, timeout)
	defer cancel()
	c := exec.CommandContext(cctx, args[0], args[1:]...)
	c.Env = []string{"PATH=/usr/sbin:/usr/bin:/sbin:/bin", "LANG=C", "HOME=" + state}
	if uid >= 0 {
		c.SysProcAttr = &syscall.SysProcAttr{Credential: &syscall.Credential{Uid: uint32(uid), Gid: uint32(gid), Groups: []uint32{}}}
	}
	var out, errout bytes.Buffer
	c.Stdout = &out
	c.Stderr = &errout
	c.Cancel = func() error { return c.Process.Signal(syscall.SIGTERM) }
	c.WaitDelay = 15 * time.Second
	e := c.Run()
	if check && e != nil {
		s := errout.String()
		if len(s) > 500 {
			s = s[:500]
		}
		panic(fmt.Errorf("COMMAND_FAILED %s %v %s", filepath.Base(args[0]), e, s))
	}
	if e != nil {
		return nil
	}
	if out.Len() == 0 {
		return []byte{}
	} // success is distinct from a failed/quiet service status
	return out.Bytes()
}
func locked(p string, uid, gid int) func() {
	read(p, uid, gid, 0600, 4096)
	fd, e := unix.Open(p, unix.O_RDWR|unix.O_NOFOLLOW|unix.O_CLOEXEC, 0)
	must(e)
	if e = unix.Flock(fd, unix.LOCK_EX|unix.LOCK_NB); e != nil {
		unix.Close(fd)
		panic(e)
	}
	return func() { unix.Close(fd) }
}
func xget(p string) []byte {
	b := make([]byte, 4096)
	n, e := unix.Lgetxattr(p, attr, b)
	must(e)
	return b[:n]
}
func in(b []byte, allowed ...[]byte) bool {
	for _, v := range allowed {
		if bytes.Equal(b, v) {
			return true
		}
	}
	return false
}

type options struct {
	Action, Addon, Key, KeySHA, ToolSHA, RC4, B16, Role, BackupKey, Work, Finish, Failpoint string
	Ack, Isolated                                                                           bool
}

func verifyAddon(o options) string {
	ancestors(o.Addon + "/manifest.json")
	pub := plain(o.Key)
	need(hash(pub) == o.KeySHA, "ADDON_KEY_UNTRUSTED")
	block, rest := pem.Decode(pub)
	need(block != nil && block.Type == "PUBLIC KEY" && len(bytes.TrimSpace(rest)) == 0, "INVALID_PUBLIC_KEY")
	pk, e := x509.ParsePKIXPublicKey(block.Bytes)
	must(e)
	ed, ok := pk.(ed25519.PublicKey)
	need(ok, "ED25519_REQUIRED")
	sums := plain(o.Addon + "/SHA256SUMS")
	need(ed25519.Verify(ed, sums, plain(o.Addon+"/SHA256SUMS.sig")), "ADDON_SIGNATURE_INVALID")
	names := map[string]bool{}
	for _, line := range strings.Split(strings.TrimSuffix(string(sums), "\n"), "\n") {
		f := strings.Split(line, "  ")
		need(len(f) == 2 && len(f[0]) == 64 && filepath.Base(f[1]) == f[1] && f[1] != "." && f[1] != ".." && !names[f[1]], "INVALID_ADDON_LIST")
		names[f[1]] = true
		need(sha(o.Addon+"/"+f[1]) == f[0], "ADDON_CONTENT_CHANGED "+f[1])
	}
	for _, n := range []string{"meshstrata-upgrade", "upgrade.sh", "manifest.json", "入口说明.md", "source-files.json", "source.tar.gz"} {
		need(names[n], "ADDON_INCOMPLETE "+n)
	}
	self, e := os.Executable()
	must(e)
	need(sha(self) == o.ToolSHA && o.ToolSHA == sha(o.Addon+"/meshstrata-upgrade"), "EXECUTING_TOOL_UNTRUSTED")
	var m struct{ Contract string }
	decode(plain(o.Addon+"/manifest.json"), &m)
	need(m.Contract == contract, "ADDON_VERSION_UNSUPPORTED")
	return hash(sums)
}

type nodeManifest struct {
	Files   map[string]string `json:"files"`
	Version string            `json:"version"`
}
type releases struct {
	Root, Exe map[string]string
	Data      map[string]map[string][]byte
	Man       map[string]nodeManifest
}

func (r *releases) call(v string, args ...string) map[string]any {
	p := profiles[v]
	root := r.Root[v]
	argv := []string{r.Exe[v], "-root", root, "-trust-key", root + "/review-key.pub", "-trust-key-sha256", p.Key}
	argv = append(argv, args...)
	var out map[string]any
	decode(run(argv, -1, -1, true, 180*time.Second), &out)
	return out
}
func verifyReleases(o options, temp string) *releases {
	r := &releases{Root: map[string]string{"old": o.RC4, "new": o.B16}, Exe: map[string]string{}, Data: map[string]map[string][]byte{}, Man: map[string]nodeManifest{}}
	for _, v := range []string{"old", "new"} {
		p := profiles[v]
		root, e := filepath.Abs(r.Root[v])
		must(e)
		r.Root[v] = root
		ancestors(root + "/RC.json")
		need(sha(root+"/RC.json") == p.Manifest && sha(root+"/review-key.pub") == p.Key, "WRONG_RC_INPUT "+v)
		b := plain(root + "/meshstrata-rc")
		need(hash(b) == p.Verifier, "RC_VERIFIER_CHANGED "+v)
		exe := temp + "/verifier-" + v
		must(os.WriteFile(exe, b, 0700))
		r.Exe[v] = exe
		r.call(v, "verify")
		node := root + "/roles/node"
		need(sha(node+"/SHA256SUMS") == p.Product, "WRONG_NODE_RELEASE")
		var m nodeManifest
		decode(plain(node+"/manifest.json"), &m)
		need(m.Files["meshstrata-agent"] == p.Agent, "WRONG_AGENT")
		r.Man[v] = m
		r.Data[v] = map[string][]byte{}
		for _, n := range []string{"meshstrata-agent", "meshstrata-controller", "manifest.json", "meshstrata-node.service", "meshstrata-node.openrc"} {
			b = plain(node + "/" + n)
			if n != "manifest.json" {
				need(hash(b) == m.Files[n], "PAYLOAD_CHANGED "+n)
			}
			r.Data[v][n] = b
		}
	}
	need(r.Man["old"].Files["mihomo"] == r.Man["new"].Files["mihomo"], "MIHOMO_MIGRATION_UNSUPPORTED")
	need(r.Man["old"].Version != r.Man["new"].Version, "SAME_VERSION_NOT_UPGRADE")
	inv := map[string]map[string]string{}
	for _, v := range []string{"old", "new"} {
		var m map[string]string
		decode(plain(r.Root[v]+"/roles/node/source-files.json"), &m)
		inv[v] = m
	}
	reviewed := map[string]bool{}
	for _, n := range []string{"agent/internal/agent/app.go", "internal/command/command.go", "internal/config/config.go", "internal/logging/logging.go", "internal/logging/rotate.go", "agent/backup/validate.go", "internal/controltest/v2.go"} {
		reviewed[n] = true
	}
	names := map[string]bool{}
	for _, m := range inv {
		for n := range m {
			names[n] = true
		}
	}
	migrations := 0
	for n := range names {
		if strings.HasPrefix(n, "controller/internal/storage/migrations/") && strings.HasSuffix(n, ".sql") {
			migrations++
			need(inv["old"][n] == inv["new"][n], "SCHEMA_MIGRATION_UNSUPPORTED")
		}
		if strings.HasSuffix(n, ".go") && !strings.HasSuffix(n, "_test.go") && (strings.HasPrefix(n, "agent/") || strings.HasPrefix(n, "internal/")) && inv["old"][n] != inv["new"][n] {
			need(reviewed[n], "UNREVIEWED_STATE_COMPATIBILITY "+n)
		}
	}
	need(migrations == 12 && inv["old"]["go.mod"] == inv["new"]["go.mod"] && inv["old"]["go.sum"] == inv["new"]["go.sum"], "LOCK_OR_SCHEMA_MISMATCH")
	return r
}

type intent struct {
	Contract string `json:"contract"`
	Package  string `json:"package"`
	Config   string `json:"config"`
	CA       string `json:"ca"`
	Init     string `json:"init"`
}
type journal struct {
	Contract, Addon, NodeID, Config, CA, Init, Work, KeySHA, Phase, Requested, Failure string
	UID, GID                                                                           int
	Markers                                                                            map[string][]byte
	RestorePoints                                                                      []map[string]any
	Health                                                                             map[string]any
	CreatedAt, FinishedAt                                                              time.Time
}

func save(j *journal) { atomic(journalPath, encode(j), 0, 0, 0600) }

type payload struct {
	Path, Name string
	Mode       fs.FileMode
}
type target struct {
	R                            *releases
	J                            *journal
	UID, GID                     int
	NodeID, Init, Unit, UnitName string
	Intent                       intent
	Marks                        map[string][]byte
	Files                        []payload
}

func newTarget(r *releases, j *journal) *target {
	need(os.Geteuid() == 0, "ROOT_REQUIRED")
	u, e := user.Lookup("meshstrata-node")
	must(e)
	g, e := user.LookupGroup("meshstrata-node")
	must(e)
	uid, e := strconv.Atoi(u.Uid)
	must(e)
	gid, e := strconv.Atoi(g.Gid)
	must(e)
	need(uid > 0 && u.Gid == g.Gid && u.HomeDir == state, "FOREIGN_ACCOUNT")
	fields := strings.Split(string(plain("/etc/passwd")), "\n")
	shellOK := false
	for _, line := range fields {
		f := strings.Split(line, ":")
		if len(f) == 7 && f[0] == "meshstrata-node" {
			shellOK = f[6] == "/sbin/nologin"
		}
	}
	need(shellOK, "FOREIGN_ACCOUNT_SHELL")
	checkNodeGroups(read("/etc/group", 0, 0, 0, 1<<20), g.Gid)

	directory(etc, 0, 0, 0755, false)
	directory(bin, 0, 0, 0755, false)
	directory(state, uid, gid, 0700, false)
	directory(etc+"/trust", uid, gid, 0700, false)
	t := &target{R: r, J: j, UID: uid, GID: gid}
	raw := read(etc+"/"+mark, 0, 0, 0600, 4096)
	decode(raw, &t.Intent)
	need(t.Intent.Contract == "meshstrata.node-install.v1" && bytes.Equal(raw, encode(t.Intent)), "INSTALL_INTENT_NONCANONICAL")
	t.Init = t.Intent.Init
	need(t.Init == "systemd" || t.Init == "openrc", "INIT_UNSUPPORTED")
	t.Unit = "/etc/systemd/system/meshstrata-node.service"
	t.UnitName = "meshstrata-node.service"
	mode := fs.FileMode(0644)
	if t.Init == "openrc" {
		t.Unit = "/etc/init.d/meshstrata-node"
		t.UnitName = "meshstrata-node.openrc"
		mode = 0755
	}
	osrel := string(osReleaseAt("/"))
	if t.Init == "systemd" {
		need((strings.Contains(osrel, "ID=ubuntu\n") || strings.Contains(osrel, "ID=\"ubuntu\"")) && exists("/run/systemd/system"), "SYSTEMD_PLATFORM_MISMATCH")
	} else {
		need((strings.Contains(osrel, "ID=alpine\n") || strings.Contains(osrel, "ID=\"alpine\"")) && exists("/sbin/openrc-run"), "OPENRC_PLATFORM_MISMATCH")
	}
	forbidden := []string{"/etc/conf.d/meshstrata-node"}
	if t.Init == "systemd" {
		forbidden = []string{"/etc/systemd/system/meshstrata-node.service.d"}
		for _, d := range []string{"/run/systemd/system", "/run/systemd/transient", "/usr/lib/systemd/system", "/lib/systemd/system"} {
			forbidden = append(forbidden, d+"/meshstrata-node.service", d+"/meshstrata-node.service.d")
		}
	}
	for _, p := range forbidden {
		need(!exists(p), "SERVICE_OVERRIDE_PRESENT "+p)
	}
	if exists("/etc/meshstrata-controller/install-state.json") {
		var m map[string]any
		decode(read("/etc/meshstrata-controller/install-state.json", 0, 0, 0600, 1<<20), &m)
		need((m["NodeID"] == nil || m["NodeID"] == "") && (m["NodeInstalled"] == nil || m["NodeInstalled"] == false), "B17_FIXED_NODE_MEMBERSHIP_UNSUPPORTED")
	}
	cfg := read(config, 0, 0, 0644, 1<<20)
	ca := read(etc+"/trust/controller-ca.pem", uid, gid, 0600, 1<<20)
	need(hash(cfg) == t.Intent.Config && hash(ca) == t.Intent.CA, "APPROVED_POLICY_OR_CA_CHANGED")
	var c struct {
		StateDir string `json:"state_dir"`
		Control  struct {
			NodeID string `json:"node_id"`
			CAFile string `json:"ca_file"`
		} `json:"control"`
		Runtime struct {
			EnableV2 bool   `json:"enable_v2"`
			Mihomo   string `json:"mihomo_binary"`
		} `json:"runtime"`
	}
	decode(cfg, &c)
	need(c.StateDir == state && c.Runtime.EnableV2 && c.Runtime.Mihomo == bin+"/mihomo" && c.Control.CAFile == etc+"/trust/controller-ca.pem" && c.Control.NodeID != "", "RUNTIME_LAYOUT_UNSUPPORTED")
	t.NodeID = c.Control.NodeID
	var cm map[string]any
	decode(cfg, &cm)
	for k := range cm {
		need(!strings.HasPrefix(k, "log_") || k == "log_level", "NEW_LOG_POLICY_NOT_BACKWARD_COMPATIBLE")
	}
	t.Marks = map[string][]byte{}
	if j != nil {
		need(j.Contract == contract && j.UID == uid && j.GID == gid && j.NodeID == t.NodeID && j.Config == t.Intent.Config && j.CA == t.Intent.CA && j.Init == t.Init, "JOURNAL_TARGET_MISMATCH")
		t.Marks = j.Markers
		for _, v := range []string{"old", "new"} {
			x := t.Intent
			x.Package = profiles[v].Product
			need(bytes.Equal(encode(x), t.Marks[v]), "JOURNAL_MARKER_BINDING_INVALID")
		}
	} else {
		need(t.Intent.Package == profiles["old"].Product, "ONLY_GENUINE_RC4_NODE_SUPPORTED")
		x := t.Intent
		x.Package = profiles["new"].Product
		t.Marks = map[string][]byte{"old": raw, "new": encode(x)}
	}
	allowed := [][]byte{raw}
	if j != nil {
		allowed = [][]byte{t.Marks["old"], t.Marks["new"]}
	}
	for _, p := range []struct {
		p    string
		u, g int
	}{{etc + "/" + mark, 0, 0}, {bin + "/" + mark, 0, 0}, {etc + "/trust/" + mark, uid, gid}} {
		need(in(read(p.p, p.u, p.g, 0600, 4096), allowed...), "INSTALL_MARKER_CONFLICT")
	}
	need(in(xget(state), allowed...), "STATE_OWNERSHIP_CONFLICT")
	t.Files = []payload{{bin + "/meshstrata-agent", "meshstrata-agent", 0755}, {bin + "/meshstrata-controller", "meshstrata-controller", 0755}, {etc + "/manifest.json", "manifest.json", 0644}, {t.Unit, t.UnitName, mode}}
	for _, p := range t.Files {
		b := read(p.Path, 0, 0, p.Mode, 128<<20)
		allowed = [][]byte{r.Data["old"][p.Name]}
		if j != nil {
			allowed = append(allowed, r.Data["new"][p.Name])
		}
		need(in(b, allowed...), "INSTALLED_PAYLOAD_FOREIGN "+p.Path)
	}
	need(hash(read(bin+"/mihomo", 0, 0, 0755, 128<<20)) == r.Man["old"].Files["mihomo"], "INSTALLED_MIHOMO_CHANGED")
	for _, n := range core {
		read(state+"/"+n, uid, gid, 0600, 32<<20)
	}
	t.idleController()
	t.loaded()
	return t
}
func (t *target) loaded() {
	if t.Init == "systemd" {
		b := run([]string{"/bin/systemctl", "show", "meshstrata-node.service", "--property=FragmentPath", "--property=DropInPaths"}, -1, -1, true, 30*time.Second)
		m := map[string]string{}
		for _, l := range strings.Split(string(b), "\n") {
			f := strings.SplitN(l, "=", 2)
			if len(f) == 2 {
				m[f[0]] = f[1]
			}
		}
		need(m["FragmentPath"] == t.Unit && m["DropInPaths"] == "", "LOADED_SERVICE_FOREIGN")
	}
}
func procs() []fs.DirEntry { d, e := os.ReadDir("/proc"); must(e); return d }
func (t *target) idleController() {
	installed := info(bin + "/meshstrata-controller")
	for _, d := range procs() {
		if _, e := strconv.Atoi(d.Name()); e != nil {
			continue
		}
		s, e := os.Stat("/proc/" + d.Name() + "/exe")
		if e == nil {
			need(!os.SameFile(s, installed), "BUNDLED_CONTROLLER_CLI_IS_RUNNING_REFUSE_SWITCH")
		}
	}
}
func (t *target) service(action string, check bool) []byte {
	a := []string{"/bin/systemctl", action, "meshstrata-node.service"}
	if t.Init == "openrc" {
		a = []string{"/sbin/rc-service", "meshstrata-node", action}
	}
	return run(a, -1, -1, check, 180*time.Second)
}
func (t *target) healthy(v string) map[string]any {
	until := time.Now().Add(35 * time.Second)
	for time.Now().Before(until) {
		must(ctx.Err())
		act := "is-active"
		if t.Init == "openrc" {
			act = "status"
		}
		active := t.service(act, false) != nil
		h := run([]string{bin + "/meshstrata-agent", "healthcheck", "-config", config}, t.UID, t.GID, false, 10*time.Second)
		ps := []string{}
		installed := info(bin + "/meshstrata-agent")
		for _, d := range procs() {
			if _, e := strconv.Atoi(d.Name()); e != nil {
				continue
			}
			p := "/proc/" + d.Name()
			s, e := os.Stat(p + "/exe")
			if e != nil || !os.SameFile(s, installed) {
				continue
			}
			ds, e := os.Stat(p)
			if e != nil || ds.Sys().(*syscall.Stat_t).Uid != uint32(t.UID) {
				continue
			}
			args, e := os.ReadFile(p + "/cmdline")
			if e != nil {
				continue
			}
			parts := bytes.Split(args, []byte{0})
			hasRun, hasConfig := false, false
			for _, a := range parts {
				hasRun = hasRun || string(a) == "run"
				hasConfig = hasConfig || string(a) == config
			}
			if hasRun && hasConfig {
				ps = append(ps, d.Name())
			}
		}
		if active && h != nil && len(ps) == 1 {
			f, e := os.Open("/proc/" + ps[0] + "/exe")
			must(e)
			hasher := sha256.New()
			_, e = io.Copy(hasher, f)
			f.Close()
			must(e)
			need(hex.EncodeToString(hasher.Sum(nil)) == profiles[v].Agent, "RUNNING_AGENT_HASH_MISMATCH")
			var health map[string]any
			decode(h, &health)
			return map[string]any{"pid": ps[0], "exe_sha256": profiles[v].Agent, "health": health}
		}
		time.Sleep(time.Second)
	}
	panic(errors.New("TARGET_HEALTH_TIMEOUT"))
}
func (t *target) stop() {
	t.service("stop", true)
	run([]string{bin + "/meshstrata-agent", "stop-runtime", "-config", config}, t.UID, t.GID, true, 60*time.Second)
}
func (t *target) switchTo(v, failpoint string) {
	t.idleController()
	for _, p := range t.Files {
		b := read(p.Path, 0, 0, p.Mode, 128<<20)
		need(in(b, t.R.Data["old"][p.Name], t.R.Data["new"][p.Name]), "PAYLOAD_CHANGED_DURING_SWITCH")
		atomic(p.Path, t.R.Data[v][p.Name], 0, 0, p.Mode)
		if failpoint == "after-agent" && p.Name == "meshstrata-agent" || failpoint == "after-template" && p.Path == t.Unit {
			panic(errors.New("TEST_INTERRUPTION_" + failpoint))
		}
	}
	for _, p := range []struct {
		p    string
		u, g int
	}{{etc + "/" + mark, 0, 0}, {bin + "/" + mark, 0, 0}, {etc + "/trust/" + mark, t.UID, t.GID}} {
		need(in(read(p.p, p.u, p.g, 0600, 4096), t.Marks["old"], t.Marks["new"]), "MARKER_CHANGED_DURING_SWITCH")
		atomic(p.p, t.Marks[v], p.u, p.g, 0600)
	}
	need(in(xget(state), t.Marks["old"], t.Marks["new"]), "STATE_MARKER_CHANGED")
	must(unix.Lsetxattr(state, attr, t.Marks[v], 0))
	syncDir(state)
	if t.Init == "systemd" {
		run([]string{"/bin/systemctl", "daemon-reload"}, -1, -1, true, 60*time.Second)
	}
	t.loaded()
}
func memory() map[string]uint64 {
	b, e := os.ReadFile("/proc/meminfo")
	must(e)
	m := map[string]uint64{}
	for _, l := range strings.Split(string(b), "\n") {
		f := strings.Fields(l)
		if len(f) >= 2 && (f[0] == "MemAvailable:" || f[0] == "SwapFree:") {
			n, e := strconv.ParseUint(f[1], 10, 64)
			must(e)
			m[strings.TrimSuffix(f[0], ":")] = n * 1024
		}
	}
	need(m["MemAvailable"] >= 256<<20, "INSUFFICIENT_MEMORY_AT_LEAST_256_MIB_AVAILABLE_REQUIRED")
	return m
}
func resources(t *target, work string) map[string]any {
	mem := memory()
	var n uint64
	must(filepath.WalkDir(state, func(p string, d fs.DirEntry, e error) error {
		if e != nil {
			return e
		}
		s, e := d.Info()
		if e != nil {
			return e
		}
		if s.IsDir() {
			return nil
		}
		need(s.Mode()&os.ModeSymlink == 0, "STATE_SYMLINK_UNSUPPORTED")
		if s.Mode()&os.ModeSocket != 0 {
			return nil
		}
		need(s.Mode().IsRegular() && s.Sys().(*syscall.Stat_t).Nlink == 1, "STATE_SPECIAL_FILE_UNSUPPORTED")
		n += uint64(s.Size())
		return nil
	}))
	var largest, delta uint64
	for _, k := range []string{"meshstrata-agent", "meshstrata-controller"} {
		for _, v := range []string{"old", "new"} {
			s := uint64(len(t.R.Data[v][k]))
			if s > largest {
				largest = s
			}
		}
		if d := len(t.R.Data["new"][k]) - len(t.R.Data["old"][k]); d > 0 {
			delta += uint64(d)
		}
	}
	rootNeed := largest + delta + (16 << 20)
	type reservation struct {
		Path  string
		Bytes uint64
	}
	group := map[uint64]reservation{}
	for _, r := range []reservation{{bin, rootNeed}, {work, n*4 + (32 << 20)}, {"/tmp", n*3 + (64 << 20)}} {
		s, e := os.Stat(r.Path)
		must(e)
		dev := s.Sys().(*syscall.Stat_t).Dev
		v := group[dev]
		v.Path = r.Path
		v.Bytes += r.Bytes
		group[dev] = v
	}
	for _, r := range group {
		var s unix.Statfs_t
		must(unix.Statfs(r.Path, &s))
		need(s.Bavail*uint64(s.Bsize) >= r.Bytes, fmt.Sprintf("INSUFFICIENT_SPACE %s needs %d", r.Path, r.Bytes))
	}
	return map[string]any{"state_bytes": n, "root_required": rootNeed, "work_required": n*4 + (32 << 20), "tmp_required": n*3 + (64 << 20), "memory": mem}
}
func validateKey(key, work string) string {
	key, e := filepath.Abs(key)
	must(e)
	b := read(key, 0, 0, 0600, 32)
	need(len(b) == 32, "RECOVERY_KEY_LENGTH")
	parent := filepath.Dir(key)
	directory(parent, 0, 0, 0700, false)
	need(parent != work && !strings.HasPrefix(parent, work+"/") && !strings.HasPrefix(work, parent+"/"), "RECOVERY_KEY_BACKUP_NOT_SEPARATED")
	return hash(b)
}
func hashes(root string) map[string]string {
	m := map[string]string{}
	for _, n := range core {
		m[n] = sha(root + "/" + n)
	}
	return m
}
func snapshot(r *releases, t *target, j *journal, key, version, label string) {
	archives := j.Work + "/archives"
	directory(archives, 0, 0, 0700, true)
	tag := fmt.Sprintf("%s-%d", label, time.Now().UnixNano())
	archive := archives + "/" + tag + ".msb"
	target := j.Work + "/v-" + strconv.FormatInt(time.Now().UnixNano(), 36)
	need(!exists(target), "VALIDATION_TARGET_EXISTS")
	before := hashes(state)
	b := r.call(version, "recovery", "backup", "-agent-config", config, "-key-file", key, "-output", archive, "-ack-services-stopped")
	rest := r.call(version, "recovery", "restore", "-input", archive, "-key-file", key, "-target", target, "-ack-snapshot-boundary", "-ack-original-node-paths")
	raw, e := json.Marshal(rest["node_views"])
	must(e)
	var views []struct {
		NodeID string `json:"node_id"`
		Image  string `json:"image"`
		State  string `json:"required_state_path"`
	}
	decode(raw, &views)
	need(len(views) == 1 && views[0].NodeID == t.NodeID && views[0].State == state && strings.HasPrefix(views[0].Image, target+"/"), "RECOVERY_NODE_MISMATCH")
	after := hashes(views[0].Image)
	need(bytes.Equal(encode(before), encode(after)) && bytes.Equal(encode(before), encode(hashes(state))), "COLD_STATE_CHANGED")
	receipt := map[string]any{"profile": version, "archive": archive, "archive_sha256": sha(archive), "backup": b, "restore": rest, "core_sha256": before, "validated_at": time.Now(), "purpose": "current compatible state validation; no state is overwritten"}
	atomic(archives+"/"+tag+".receipt.json", encode(receipt), 0, 0, 0600)
	j.RestorePoints = append(j.RestorePoints, receipt)
	save(j)
	must(os.RemoveAll(target))
	syncDir(j.Work)
}
func action(o options) any {
	addon := verifyAddon(o)
	memory()
	tmp, e := os.MkdirTemp("/tmp", "core-upgrade-")
	must(e)
	defer os.RemoveAll(tmp)
	r := verifyReleases(o, tmp)
	if o.Action == "verify" {
		return map[string]any{"status": "upgrade_inputs_verified", "addon_sha256": addon, "roles": []string{"node"}, "direction": "rc4-node -> b16-node", "profiles": profiles, "target_runtime": "static linux/amd64; no Python/OpenSSL"}
	}
	if o.Action == "keygen" {
		need(o.BackupKey != "", "BACKUP_KEY_FILE_REQUIRED")
		return r.call("old", "recovery", "keygen", "-output", o.BackupKey)
	}
	need(os.Geteuid() == 0, "ROOT_REQUIRED")
	ancestors(etc + "/install.lock")
	unlock := locked(etc+"/install.lock", 0, 0)
	defer unlock()
	var j *journal
	if exists(journalDir) {
		directory(journalDir, 0, 0, 0700, false)
	}
	if exists(journalPath) {
		j = &journal{}
		decode(read(journalPath, 0, 0, 0600, 16<<20), j)
	}
	t := newTarget(r, j)
	if o.Action == "status" {
		return map[string]any{"status": "managed_node", "intent": t.Intent, "journal": j}
	}
	if o.Action == "preflight" {
		need(j == nil, "JOURNAL_EXISTS_USE_RESUME_OR_ROLLBACK")
		t.healthy("old")
		need(o.Work != "" && !exists(o.Work), "WORK_DIR_MUST_BE_NEW")
		directory(filepath.Dir(o.Work), 0, 0, 0755, false)
		return map[string]any{"status": "upgrade_preflight_ok", "node_id": t.NodeID, "resources": resources(t, filepath.Dir(o.Work)), "requires": "cold backup/empty-target restore before switch; maintenance acknowledgement"}
	}
	need(o.Ack && o.BackupKey != "", "MAINTENANCE_ACK_AND_KEY_REQUIRED")
	need(o.Failpoint == "" || o.Isolated, "FAILPOINT_REQUIRES_ISOLATED_TEST_ACK")
	destination := "new"
	if o.Action == "upgrade" {
		need(j == nil, "JOURNAL_EXISTS_USE_RESUME_OR_ROLLBACK")
		t.healthy("old")
		need(o.Work != "" && len(o.Work) <= 56 && filepath.IsAbs(o.Work) && filepath.Clean(o.Work) == o.Work && !exists(o.Work), "WORK_DIR_NEW_SHORT_ABSOLUTE_PATH_REQUIRED")
		directory(filepath.Dir(o.Work), 0, 0, 0755, false)
		resources(t, filepath.Dir(o.Work))
		kh := validateKey(o.BackupKey, o.Work)
		directory(journalDir, 0, 0, 0700, true)
		directory(o.Work, 0, 0, 0755, true)
		j = &journal{Contract: contract, Addon: addon, UID: t.UID, GID: t.GID, NodeID: t.NodeID, Config: t.Intent.Config, CA: t.Intent.CA, Init: t.Init, Work: o.Work, KeySHA: kh, Phase: "prepared", Markers: t.Marks, CreatedAt: time.Now(), RestorePoints: []map[string]any{}}
		save(j)
		t.J = j
	} else {
		need(j != nil && j.Addon == addon, "NO_MATCHING_AUTHORIZED_UPGRADE_JOURNAL")
		destination = o.Finish
		if o.Action == "rollback" {
			destination = "old"
		}
		directory(j.Work, 0, 0, 0755, false)
		resources(t, j.Work)
		need(validateKey(o.BackupKey, j.Work) == j.KeySHA, "WRONG_RECOVERY_KEY")
	}
	j.Requested = destination
	j.Phase = "stopping"
	save(j)
	t.stop()
	j.Phase = "stopped"
	save(j)
	version := "new"
	if destination == "old" || len(j.RestorePoints) == 0 {
		version = "old"
	}
	snapshot(r, t, j, o.BackupKey, version, "before-"+destination)
	j.Phase = "switching"
	save(j)
	func() {
		unlock := locked(state+"/process.lock", t.UID, t.GID)
		defer unlock()
		t.switchTo(destination, o.Failpoint)
		j.Phase = "payloads_consistent"
		save(j)
	}()
	need(o.Failpoint != "before-start", "TEST_INTERRUPTION_BEFORE_START")
	failure := attempt(func() {
		t.service("start", true)
		j.Phase = "checking_health"
		save(j)
		need(o.Failpoint != "after-start", "TEST_FAILURE_AFTER_START")
		j.Health = t.healthy(destination)
	})
	if failure != nil {
		must(ctx.Err())
		t.stop()
		j.Phase = "fallback_validating_current"
		j.Failure = failure.Error()
		save(j)
		snapshot(r, t, j, o.BackupKey, "old", "fallback-current")
		func() { unlock := locked(state+"/process.lock", t.UID, t.GID); defer unlock(); t.switchTo("old", "") }()
		t.service("start", true)
		j.Health = t.healthy("old")
		j.Phase = "rolled_back"
		save(j)
		panic(errors.New("UPGRADE_FAILED_OLD_VERSION_RESTORED_CURRENT_STATE_RETAINED"))
	}
	j.Phase = "upgraded"
	if destination == "old" {
		j.Phase = "rolled_back"
	}
	j.FinishedAt = time.Now()
	save(j)
	return map[string]any{"status": j.Phase, "node_id": t.NodeID, "health": j.Health, "work": j.Work, "restore_points": j.RestorePoints, "boundary": "local state retained; verify fresh Controller observations/business/revocations before reopening; original snapshot is disaster recovery only"}
}
func parse() options {
	need(len(os.Args) >= 2, "usage: upgrade verify|keygen|preflight|upgrade|resume|rollback|status [flags]")
	o := options{Action: os.Args[1]}
	need(strings.Contains("|verify|keygen|preflight|upgrade|resume|rollback|status|", "|"+o.Action+"|"), "ACTION_UNSUPPORTED")
	f := flag.NewFlagSet("upgrade", flag.ContinueOnError)
	f.StringVar(&o.Addon, "addon-dir", "", "signed addon directory")
	f.StringVar(&o.Key, "trust-key", "", "independently approved public key")
	f.StringVar(&o.KeySHA, "trust-key-sha256", "", "independent public key file SHA256")
	f.StringVar(&o.ToolSHA, "tool-sha256", "", "independent tool SHA256")
	f.StringVar(&o.RC4, "rc4", "", "unchanged accepted RC4 directory")
	f.StringVar(&o.B16, "b16", "", "unchanged accepted B16 RC1 directory")
	f.StringVar(&o.Role, "role", "node", "supported role: node only")
	f.StringVar(&o.BackupKey, "backup-key-file", "", "separate private B18 recovery key")
	f.StringVar(&o.Work, "work-dir", "", "new short absolute root-owned work directory")
	f.StringVar(&o.Finish, "finish", "new", "old or new")
	f.StringVar(&o.Failpoint, "test-failpoint", "", "isolated test: after-agent, after-template, before-start, after-start")
	f.BoolVar(&o.Ack, "ack-maintenance-window", false, "control writes paused and external business isolated")
	f.BoolVar(&o.Isolated, "ack-isolated-test", false, "failure injection is isolated own data only")
	must(f.Parse(os.Args[2:]))
	need(f.NArg() == 0 && o.Addon != "" && o.Key != "" && o.KeySHA != "" && o.ToolSHA != "" && o.RC4 != "" && o.B16 != "", "REQUIRED_TRUST_AND_INPUT_FLAGS")
	need(o.Role == "node", "ROLE_UNSUPPORTED")
	need(o.Finish == "old" || o.Finish == "new", "FINISH_UNSUPPORTED")
	need(o.Failpoint == "" || strings.Contains("|after-agent|after-template|before-start|after-start|", "|"+o.Failpoint+"|"), "FAILPOINT_UNSUPPORTED")
	return o
}
func main() {
	runtime.GOMAXPROCS(1)
	unix.Umask(0077)
	var cancel context.CancelFunc
	ctx, cancel = signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM, syscall.SIGHUP)
	defer cancel()
	code := 0
	func() {
		defer func() {
			if e := recover(); e != nil {
				b := encode(map[string]any{"status": "refused_or_resume_required", "error": fmt.Sprint(e), "journal": journalPath, "recovery": "No state rewind. Use the same signed entry and original key: resume --finish old|new. Unknown state remains stopped."})
				os.Stderr.Write(b)
				code = 1
			}
		}()
		out := action(parse())
		os.Stdout.Write(encode(out))
	}()
	os.Exit(code)
}
