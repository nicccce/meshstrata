// A small local service installer bound to the immutable B16 node package.
package main

import (
	"bufio"
	"bytes"
	"context"
	"crypto/rand"
	"crypto/tls"
	"crypto/x509"
	_ "embed"
	"encoding/base64"
	"encoding/json"
	"encoding/pem"
	"errors"
	"flag"
	"fmt"
	"io"
	"net"
	"net/http"
	"net/netip"
	"net/url"
	"os"
	"os/exec"
	"os/signal"
	"os/user"
	"path/filepath"
	"reflect"
	"sort"
	"strconv"
	"strings"
	"syscall"
	"time"

	product "github.com/nicccce/meshstrata/installer/node"
	"github.com/nicccce/meshstrata/internal/config"
	"github.com/nicccce/meshstrata/internal/control"
	"github.com/nicccce/meshstrata/internal/pki"
	"golang.org/x/sys/unix"
)

//go:embed templates/meshstrata-controller.service
var systemdTemplate []byte

//go:embed templates/meshstrata-controller.openrc
var openrcTemplate []byte

const name = "meshstrata-controller"
const etc = "/etc/meshstrata-controller"
const stateDir = "/var/lib/meshstrata-controller"
const binDir = "/opt/meshstrata-controller"
const cfgPath = etc + "/controller.json"
const executable = binDir + "/meshstrata-controller"
const statePath = etc + "/install-state.json"

type stringsFlag []string

func (s *stringsFlag) String() string     { return strings.Join(*s, ",") }
func (s *stringsFlag) Set(v string) error { *s = append(*s, v); return nil }

type options struct {
	Delta, DeltaKey, DeltaSHA, RecoveryDir, RecoveryKey, RecoverySHA, BackupKey, BackupOutput, BackupInput, RestoreTarget                                                                                 string
	AgentConfigs                                                                                                                                                                                          stringsFlag
	Stopped, SnapshotBoundary, OriginalNodePaths                                                                                                                                                          bool
	Addon, AddonKey, AddonSHA, Product, ProductKey, ProductSHA, Role, Component, Platform, Origin, Listen, ControlOrigin, ControlListen, TLSMode, Cert, Key, CA, CASHA, NodeInput, NodeCA, NodeCASHA, API string
	Canary, Names, ProtectEndpoints, ProtectNetworks, ProtectInterfaces                                                                                                                                   stringsFlag
	Approve, AdminStdin, RenewBootstrap                                                                                                                                                                   bool
}
type policy struct {
	Origin, Listen, ControlOrigin, ControlListen string
	Names, Canary                                []string
}
type intent struct {
	Contract, Product, Addon, Init string
	Policy                         policy
}
type progress struct {
	Contract      string
	UID, GID      int
	ConfigHash    string
	Initialized   bool
	Materials     map[string]string `json:",omitempty"`
	PendingConfig []byte            `json:",omitempty"`
	NodeID        string            `json:",omitempty"`
	NodeInstalled bool              `json:",omitempty"`
}
type credentials struct {
	Username string `json:"username"`
	Password string `json:"password"`
}

func fail(code string) error { return errors.New(code) }
func platform() (string, error) {
	b, e := os.ReadFile("/etc/os-release")
	if e != nil {
		return "", fail("B17_PLATFORM_UNSUPPORTED")
	}
	id := ""
	for _, l := range strings.Split(string(b), "\n") {
		if strings.HasPrefix(l, "ID=") {
			id = strings.Trim(l[3:], "\"'")
		}
	}
	if id == "ubuntu" {
		if s, e := os.Stat("/run/systemd/system"); e == nil && s.IsDir() {
			return "systemd", nil
		}
	}
	if id == "alpine" {
		if _, e := os.Stat("/sbin/openrc-run"); e == nil {
			return "openrc", nil
		}
	}
	return "", fail("B17_PLATFORM_UNSUPPORTED")
}
func origin(s string) (string, error) {
	u, e := url.Parse(s)
	if len(s) > 2048 || e != nil || u.Scheme != "https" || u.Host == "" || u.User != nil || u.Opaque != "" || u.RawQuery != "" || u.Fragment != "" || u.Path != "" && u.Path != "/" {
		return "", fail("B17_PUBLIC_POLICY_INVALID")
	}
	if u.Port() != "" {
		p, e := strconv.Atoi(u.Port())
		if e != nil || p < 1 || p > 65535 {
			return "", fail("B17_PUBLIC_POLICY_INVALID")
		}
	}
	return strings.TrimRight(u.String(), "/"), nil
}
func makePolicy(o options, init string) (policy, error) {
	var p policy
	var e error
	p.Origin, e = origin(o.Origin)
	if e != nil {
		return p, e
	}
	p.ControlOrigin, e = origin(o.ControlOrigin)
	if e != nil {
		return p, e
	}
	p.Listen = o.Listen
	p.ControlListen = o.ControlListen
	if p.Listen == p.ControlListen {
		return p, fail("B17_PUBLIC_POLICY_INVALID")
	}
	for _, a := range []string{p.Listen, p.ControlListen} {
		ep, e := netip.ParseAddrPort(a)
		if e != nil || ep.Port() == 0 || ep.Addr().Zone() != "" || ep.Addr().IsMulticast() || init == "openrc" && ep.Port() < 1024 {
			return p, fail("B17_LISTEN_POLICY_INVALID")
		}
	}
	p.Names = append([]string{}, o.Names...)
	for _, s := range []string{p.Origin, p.ControlOrigin} {
		u, _ := url.Parse(s)
		p.Names = append(p.Names, u.Hostname())
	}
	sort.Strings(p.Names)
	p.Names = unique(p.Names)
	if len(p.Names) > 16 {
		return p, fail("B17_PUBLIC_POLICY_INVALID")
	}
	for _, s := range p.Names {
		if s == "" || len(s) > 253 || strings.ContainsAny(s, " /\t\n\r") {
			return p, fail("B17_PUBLIC_POLICY_INVALID")
		}
	}
	for _, s := range o.Canary {
		a, e := netip.ParseAddrPort(s)
		if e != nil || a.Port() == 0 || a.Addr().IsUnspecified() || a.Addr().IsMulticast() {
			return p, fail("B17_CANARY_REQUIRED")
		}
		p.Canary = append(p.Canary, a.String())
	}
	sort.Strings(p.Canary)
	p.Canary = unique(p.Canary)
	if len(p.Canary) < 1 || len(p.Canary) > 8 {
		return p, fail("B17_CANARY_REQUIRED")
	}
	return p, nil
}
func unique(s []string) []string {
	out := []string{}
	for _, x := range s {
		if len(out) == 0 || out[len(out)-1] != x {
			out = append(out, x)
		}
	}
	return out
}
func makeConfig(p policy, web, bootstrap string) config.Controller {
	probes := []netip.AddrPort{}
	for _, s := range p.Canary {
		probes = append(probes, netip.MustParseAddrPort(s))
	}
	return config.Controller{Common: config.Common{StateDir: stateDir, LogLevel: "warn", LogFileBytes: 5 << 20, LogFiles: 4, LogTotalBytes: 20 << 20, LogRetentionSeconds: 604800}, ListenAddress: p.Listen, Secure: &config.ControllerSecure{EnableV2: true, PublicOrigin: p.Origin, EgressProbes: probes, TLSCertFile: web + "/web-cert.pem", TLSKeyFile: web + "/web-key.pem", WebCAFile: web + "/web-ca.pem", AllowedOrigins: []string{p.Origin}, CurrentKeyID: "service-v1", KeyFiles: map[string]string{"service-v1": etc + "/keys/master.key"}, BootstrapFile: bootstrap, ControlListenAddress: p.ControlListen, ControllerURL: p.ControlOrigin, ServerNames: p.Names}}
}
func quiet(ctx context.Context, cmd string, args ...string) error {
	ctx, cancel := context.WithTimeout(ctx, 45*time.Second)
	defer cancel()
	c := exec.CommandContext(ctx, cmd, args...)
	c.Env = []string{"PATH=/usr/sbin:/usr/bin:/sbin:/bin", "LANG=C"}
	if c.Run() != nil {
		return fail("B17_SERVICE_UNAVAILABLE")
	}
	return nil
}
func output(ctx context.Context, cmd string, args ...string) (string, error) {
	ctx, cancel := context.WithTimeout(ctx, 10*time.Second)
	defer cancel()
	c := exec.CommandContext(ctx, cmd, args...)
	c.Env = []string{"PATH=/usr/sbin:/usr/bin:/sbin:/bin", "LANG=C"}
	b, e := c.Output()
	if e != nil {
		return "", fail("B17_SERVICE_UNAVAILABLE")
	}
	return strings.TrimSpace(string(b)), nil
}
func service(ctx context.Context, init, svc, action string) error {
	if init == "systemd" {
		return quiet(ctx, "systemctl", action, svc+".service")
	}
	if action == "enable" {
		return quiet(ctx, "rc-update", "add", svc, "default")
	}
	return quiet(ctx, "rc-service", svc, action)
}
func active(ctx context.Context, init, svc string) bool {
	if init == "systemd" {
		return quiet(ctx, "systemctl", "is-active", "--quiet", svc+".service") == nil
	}
	return service(ctx, init, svc, "status") == nil
}
func unitPath(init, svc string) string {
	if init == "systemd" {
		return "/etc/systemd/system/" + svc + ".service"
	}
	return "/etc/init.d/" + svc
}
func collisionPaths(svc string) []string {
	out := []string{}
	for _, p := range []string{"/etc/systemd/system/", "/run/systemd/system/", "/run/systemd/transient/", "/usr/lib/systemd/system/", "/lib/systemd/system/"} {
		out = append(out, p+svc+".service", p+svc+".service.d")
	}
	return append(out, "/etc/init.d/"+svc, "/etc/conf.d/"+svc, "/etc/default/"+svc, "/etc/runlevels/default/"+svc, "/run/"+svc+".pid", "/run/supervise-daemon/"+svc, "/run/openrc/started/"+svc)
}
func initialCollision(ctx context.Context, init string) error {
	for _, p := range append([]string{binDir, stateDir}, collisionPaths(name)...) {
		if _, e := os.Lstat(p); !errors.Is(e, os.ErrNotExist) {
			return conflict
		}
	}
	if _, e := user.Lookup(name); e == nil {
		return conflict
	}
	if _, e := user.LookupGroup(name); e == nil {
		return conflict
	}
	if init == "systemd" {
		v, e := output(ctx, "systemctl", "show", "--property=FragmentPath", "--value", name+".service")
		if e == nil && v != "" {
			return conflict
		}
	}
	return nil
}
func account(ctx context.Context, init string) (int, int, error) {
	g, e := user.LookupGroup(name)
	if e != nil {
		if init == "systemd" {
			e = quiet(ctx, "groupadd", "--system", name)
		} else {
			e = quiet(ctx, "addgroup", "-S", name)
		}
		if e != nil {
			return 0, 0, e
		}
		g, e = user.LookupGroup(name)
	}
	if e != nil {
		return 0, 0, conflict
	}
	gid, e := strconv.Atoi(g.Gid)
	if e != nil || gid == 0 {
		return 0, 0, conflict
	}
	u, e := user.Lookup(name)
	if e != nil {
		if init == "systemd" {
			e = quiet(ctx, "useradd", "--system", "--gid", name, "--home-dir", stateDir, "--no-create-home", "--shell", "/sbin/nologin", name)
		} else {
			e = quiet(ctx, "adduser", "-S", "-D", "-H", "-h", stateDir, "-s", "/sbin/nologin", "-G", name, name)
		}
		if e != nil {
			return 0, 0, e
		}
		u, e = user.Lookup(name)
	}
	if e != nil || u.Gid != g.Gid || u.HomeDir != stateDir {
		return 0, 0, conflict
	}
	uid, e := strconv.Atoi(u.Uid)
	if e != nil || uid == 0 {
		return 0, 0, conflict
	}
	b, _ := os.ReadFile("/etc/passwd")
	ok := false
	for _, l := range strings.Split(string(b), "\n") {
		f := strings.Split(l, ":")
		if len(f) == 7 && f[0] == name {
			ok = f[6] == "/sbin/nologin"
		}
	}
	ids, e := u.GroupIds()
	if !ok || e != nil {
		return 0, 0, conflict
	}
	for _, id := range ids {
		if id != g.Gid {
			return 0, 0, conflict
		}
	}
	return uid, gid, nil
}
func validateService(ctx context.Context, init, svc string, want []byte) error {
	b, s, e := plain(unitPath(init, svc), 65536)
	mode := os.FileMode(0644)
	if init == "openrc" {
		mode = 0755
	}
	if e != nil || hash(b) != hash(want) || s.Sys().(*syscall.Stat_t).Uid != 0 || s.Sys().(*syscall.Stat_t).Gid != 0 || s.Mode().Perm() != mode {
		return conflict
	}
	for _, p := range collisionPaths(svc) {
		if p == unitPath(init, svc) || strings.HasPrefix(p, "/etc/runlevels/") || strings.HasPrefix(p, "/run/openrc/started/") || p == "/run/"+svc+".pid" || p == "/run/supervise-daemon/"+svc {
			continue
		}
		if _, e := os.Lstat(p); !errors.Is(e, os.ErrNotExist) {
			return conflict
		}
	}
	if init == "systemd" {
		for _, prop := range []string{"FragmentPath", "DropInPaths"} {
			v, e := output(ctx, "systemctl", "show", "--property="+prop, "--value", svc+".service")
			if e != nil {
				return e
			}
			if prop == "FragmentPath" && v != unitPath(init, svc) || prop == "DropInPaths" && v != "" {
				return conflict
			}
		}
	}
	return nil
}
func save(s progress) error { return replace(statePath, encode(s), 0600, 0, 0) }
func load() (intent, progress, []byte, error) {
	var m intent
	var s progress
	b, st, e := plain(etc+"/"+marker, 16384)
	if e != nil || st.Mode().Perm() != 0600 || st.Sys().(*syscall.Stat_t).Uid != 0 || json.Unmarshal(b, &m) != nil || m.Contract != "meshstrata.controller-install.v1" {
		return m, s, nil, conflict
	}
	raw, info, e := plain(statePath, 32768)
	if errors.Is(e, os.ErrNotExist) {
		return m, s, b, nil
	}
	if e != nil || info.Mode().Perm() != 0600 || info.Sys().(*syscall.Stat_t).Uid != 0 || json.Unmarshal(raw, &s) != nil || s.Contract != "meshstrata.controller-install-state.v1" {
		return m, s, nil, conflict
	}
	return m, s, b, nil
}
func cfgOwned(s *progress) (config.Controller, error) {
	var zero config.Controller
	if len(s.PendingConfig) > 0 {
		old, _, e := plain(cfgPath, 65536)
		if e != nil {
			return zero, e
		}
		if hash(old) != s.ConfigHash && hash(old) != hash(s.PendingConfig) {
			return zero, conflict
		}
		if e = replace(cfgPath, s.PendingConfig, 0644, 0, 0); e != nil {
			return zero, e
		}
		s.ConfigHash = hash(s.PendingConfig)
		s.PendingConfig = nil
		if e = save(*s); e != nil {
			return zero, e
		}
	}
	b, info, e := plain(cfgPath, 65536)
	if e != nil || hash(b) != s.ConfigHash || info.Mode().Perm() != 0644 || info.Sys().(*syscall.Stat_t).Uid != 0 {
		return zero, conflict
	}
	cfg, e := config.LoadController(cfgPath)
	if e != nil || cfg.StateDir != stateDir || cfg.Secure == nil {
		return zero, conflict
	}
	return cfg, nil
}
func installed(s progress, mark []byte) error {
	if s.UID <= 0 || s.GID <= 0 {
		return conflict
	}
	for _, p := range []struct {
		path     string
		mode     os.FileMode
		uid, gid int
	}{{etc, 0755, 0, 0}, {binDir, 0755, 0, 0}, {stateDir, 0700, s.UID, s.GID}} {
		if _, e := os.Lstat(p.path); e != nil {
			return conflict
		}
		if e := ownedDir(p.path, p.mode, p.uid, p.gid, mark); e != nil {
			return e
		}
	}
	b, st, e := plain(executable, 64<<20)
	if e != nil || hash(b) != controllerHash || st.Sys().(*syscall.Stat_t).Uid != 0 || st.Mode().Perm() != 0755 {
		return conflict
	}
	return nil
}
func preflightPorts(p policy) error {
	listeners := []net.Listener{}
	defer func() {
		for _, l := range listeners {
			l.Close()
		}
	}()
	for _, a := range []string{p.Listen, p.ControlListen} {
		l, e := net.Listen("tcp", a)
		if e != nil {
			return fail("B17_PORT_IN_USE")
		}
		listeners = append(listeners, l)
	}
	return nil
}
func space(needed int64) error {
	for _, path := range []string{"/opt", "/var/lib"} {
		var s unix.Statfs_t
		if unix.Statfs(path, &s) != nil || uint64(s.Bavail)*uint64(s.Bsize) < uint64(needed) {
			return fail("B17_INSUFFICIENT_SPACE")
		}
	}
	return nil
}
func child(ctx context.Context, s progress, args ...string) error {
	c := exec.CommandContext(ctx, executable, args...)
	c.Env = []string{"PATH=/usr/sbin:/usr/bin:/sbin:/bin", "LANG=C", "HOME=" + stateDir}
	c.SysProcAttr = &syscall.SysProcAttr{Credential: &syscall.Credential{Uid: uint32(s.UID), Gid: uint32(s.GID)}, Pdeathsig: syscall.SIGTERM}
	if c.Run() != nil {
		return fail("B17_CONTROLLER_CONFIG_INVALID")
	}
	return nil
}
func admin(ctx context.Context, o options) ([]byte, error) {
	var b []byte
	var e error
	if o.AdminStdin {
		b, e = protectedInput(os.Stdin, 4096)
		if e != nil {
			return nil, e
		}
	} else {
		f, e := os.OpenFile("/dev/tty", os.O_RDWR, 0)
		if e != nil {
			return nil, fail("B17_ADMIN_INPUT_REQUIRED")
		}
		defer f.Close()
		done := make(chan struct{})
		original := make(chan *unix.Termios, 1)
		defer close(done)
		go func() {
			select {
			case <-ctx.Done():
				select {
				case term := <-original:
					_ = unix.IoctlSetTermios(int(f.Fd()), unix.TCSETS, term)
				default:
				}
				f.Close()
			case <-done:
			}
		}()
		reader := bufio.NewReader(io.LimitReader(f, 2048))
		fmt.Fprint(f, "Administrator username: ")
		u, e := reader.ReadString('\n')
		if e != nil {
			return nil, e
		}
		term, e := unix.IoctlGetTermios(int(f.Fd()), unix.TCGETS)
		if e != nil {
			return nil, e
		}
		original <- term
		hidden := *term
		hidden.Lflag &^= unix.ECHO
		fmt.Fprint(f, "Password (hidden, at least12 chars): ")
		if unix.IoctlSetTermios(int(f.Fd()), unix.TCSETS, &hidden) != nil {
			return nil, fail("B17_ADMIN_INPUT_REQUIRED")
		}
		defer unix.IoctlSetTermios(int(f.Fd()), unix.TCSETS, term)
		pw, e := reader.ReadString('\n')
		_ = unix.IoctlSetTermios(int(f.Fd()), unix.TCSETS, term)
		fmt.Fprintln(f)
		if e != nil {
			return nil, e
		}
		b = encode(credentials{strings.TrimSpace(u), strings.TrimSuffix(strings.TrimSuffix(pw, "\n"), "\r")})
	}
	var in credentials
	if control.UniqueJSON(b) == false || json.Unmarshal(b, &in) != nil || len(in.Username) < 1 || len(in.Username) > 64 || len(in.Password) < 12 || len(in.Password) > 1024 {
		clear(b)
		return nil, fail("B17_ADMIN_INPUT_INVALID")
	}
	for _, c := range in.Username {
		if !(c >= 'a' && c <= 'z' || c >= 'A' && c <= 'Z' || c >= '0' && c <= '9' || c == '_' || c == '-' || c == '.') {
			clear(b)
			return nil, fail("B17_ADMIN_INPUT_INVALID")
		}
	}
	if len(b) > 4096 {
		clear(b)
		return nil, fail("B17_ADMIN_INPUT_INVALID")
	}
	return b, nil
}
func tlsData(cert, key, ca []byte, pin, host string) (*x509.Certificate, error) {
	authority, e := pki.ParseCertificate(ca)
	if e != nil || !authority.IsCA || pki.Fingerprint(authority) != pin {
		return nil, fail("B17_TLS_CA_UNTRUSTED")
	}
	pair, e := tls.X509KeyPair(cert, key)
	if e != nil {
		return nil, fail("B17_TLS_KEY_MISMATCH")
	}
	leaf, e := x509.ParseCertificate(pair.Certificate[0])
	if e != nil {
		return nil, fail("B17_TLS_INVALID")
	}
	roots := x509.NewCertPool()
	roots.AddCert(authority)
	inter := x509.NewCertPool()
	for _, d := range pair.Certificate[1:] {
		c, e := x509.ParseCertificate(d)
		if e != nil {
			return nil, fail("B17_TLS_INVALID")
		}
		inter.AddCert(c)
	}
	if _, e = leaf.Verify(x509.VerifyOptions{DNSName: host, Roots: roots, Intermediates: inter, CurrentTime: time.Now()}); e != nil {
		return nil, fail("B17_TLS_CHAIN_SAN_OR_TIME_INVALID")
	}
	return leaf, nil
}
func imported(o options, p policy) (map[string][]byte, error) {
	files := map[string][]byte{}
	for n, path := range map[string]string{"web-cert.pem": o.Cert, "web-key.pem": o.Key, "web-ca.pem": o.CA} {
		b, st, e := plain(path, 1<<20)
		if e != nil {
			return nil, fail("B17_TLS_INPUT_UNSAFE")
		}
		if n == "web-key.pem" {
			owner := int(st.Sys().(*syscall.Stat_t).Uid)
			allowed := owner == os.Geteuid()
			if u, e := strconv.Atoi(os.Getenv("SUDO_UID")); e == nil {
				allowed = allowed || u == owner
			}
			parent, _ := os.Stat(filepath.Dir(path))
			if !allowed || st.Mode().Perm() != 0600 || parent == nil || parent.Mode().Perm() != 0700 || parent.Sys().(*syscall.Stat_t).Uid != uint32(owner) {
				return nil, fail("B17_TLS_INPUT_UNSAFE")
			}
		}
		files[n] = b
	}
	u, _ := url.Parse(p.Origin)
	if _, e := tlsData(files["web-cert.pem"], files["web-key.pem"], files["web-ca.pem"], o.CASHA, u.Hostname()); e != nil {
		return nil, e
	}
	return files, nil
}
func random(n int) []byte {
	b := make([]byte, n)
	if _, e := rand.Read(b); e != nil {
		panic(e)
	}
	return b
}
func bootstrap() map[string][]byte {
	seed := random(32)
	proof := []byte(base64.RawURLEncoding.EncodeToString(seed))
	clear(seed)
	return map[string][]byte{"bootstrap-proof": proof, "bootstrap.json": encode(struct {
		SHA256    string    `json:"sha256"`
		ExpiresAt time.Time `json:"expires_at"`
	}{hash(proof), time.Now().UTC().Add(30 * time.Minute)})}
}
func newMaterial(o options, p policy) (map[string][]byte, error) {
	var files map[string][]byte
	var e error
	if o.TLSMode == "local" {
		ca, raw, e := pki.GenerateCA(time.Now())
		if e != nil {
			return nil, e
		}
		clear(raw)
		cert, e := ca.ServerCertificate(p.Names, time.Now())
		if e != nil {
			return nil, e
		}
		key, e := x509.MarshalPKCS8PrivateKey(cert.PrivateKey)
		if e != nil {
			return nil, e
		}
		files = map[string][]byte{"web-ca.pem": ca.PEM, "web-cert.pem": pem.EncodeToMemory(&pem.Block{Type: "CERTIFICATE", Bytes: cert.Certificate[0]}), "web-key.pem": pem.EncodeToMemory(&pem.Block{Type: "PRIVATE KEY", Bytes: key})}
		clear(key)
	} else if o.TLSMode == "import" {
		files, e = imported(o, p)
		if e != nil {
			return nil, e
		}
	} else {
		return nil, fail("B17_TLS_MODE_REQUIRED")
	}
	files["master.key"] = random(32)
	for n, b := range bootstrap() {
		files[n] = b
	}
	return files, nil
}
func materialDir(path string, files map[string][]byte, s progress, mark []byte) error {
	if ancestors(path) != nil {
		return conflict
	}
	if _, e := os.Lstat(path); !errors.Is(e, os.ErrNotExist) {
		return conflict
	}
	tmp, e := os.MkdirTemp(filepath.Dir(path), ".b17-material-")
	if e != nil {
		return e
	}
	defer os.RemoveAll(tmp)
	if e = os.Chown(tmp, s.UID, s.GID); e != nil {
		return e
	}
	if e = os.Chmod(tmp, 0700); e != nil {
		return e
	}
	for n, b := range files {
		if filepath.Base(n) != n {
			return conflict
		}
		if e = writeNew(filepath.Join(tmp, n), b, 0600, s.UID, s.GID); e != nil {
			return e
		}
	}
	if e = writeNew(tmp+"/"+marker, mark, 0600, s.UID, s.GID); e != nil {
		return e
	}
	if e = syncdir(tmp); e != nil {
		return e
	}
	if e = unix.Renameat2(unix.AT_FDCWD, tmp, unix.AT_FDCWD, path, unix.RENAME_NOREPLACE); e != nil {
		return e
	}
	return syncdir(filepath.Dir(path))
}
func client(cfg config.Controller) (*http.Client, error) {
	ca, e := os.ReadFile(cfg.Secure.WebCAFile)
	if e != nil {
		return nil, fail("B17_HTTPS_UNAVAILABLE")
	}
	roots := x509.NewCertPool()
	if !roots.AppendCertsFromPEM(ca) {
		return nil, fail("B17_HTTPS_UNAVAILABLE")
	}
	host, _ := url.Parse(cfg.Secure.PublicOrigin)
	addr := netip.MustParseAddrPort(cfg.ListenAddress)
	if addr.Addr().IsUnspecified() {
		if addr.Addr().Is4() {
			addr = netip.AddrPortFrom(netip.MustParseAddr("127.0.0.1"), addr.Port())
		} else {
			addr = netip.AddrPortFrom(netip.IPv6Loopback(), addr.Port())
		}
	}
	tr := &http.Transport{TLSClientConfig: &tls.Config{MinVersion: tls.VersionTLS13, RootCAs: roots, ServerName: host.Hostname()}, DialContext: func(ctx context.Context, network, _ string) (net.Conn, error) {
		return (&net.Dialer{Timeout: 3 * time.Second}).DialContext(ctx, network, addr.String())
	}}
	return &http.Client{Transport: tr, Timeout: 5 * time.Second, CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}, nil
}
func request(ctx context.Context, cfg config.Controller, method, path string, body []byte, proof string) (int, []byte, error) {
	c, e := client(cfg)
	if e != nil {
		return 0, nil, e
	}
	defer c.CloseIdleConnections()
	req, e := http.NewRequestWithContext(ctx, method, cfg.Secure.PublicOrigin+path, bytes.NewReader(body))
	if e != nil {
		return 0, nil, e
	}
	if body != nil {
		req.Header.Set("Content-Type", "application/json")
		req.Header.Set("Origin", cfg.Secure.PublicOrigin)
	}
	if proof != "" {
		req.Header.Set("X-Meshstrata-Bootstrap", proof)
	}
	res, e := c.Do(req)
	if e != nil {
		return 0, nil, fail("B17_HTTPS_UNAVAILABLE")
	}
	defer res.Body.Close()
	b, e := io.ReadAll(io.LimitReader(res.Body, 65536))
	return res.StatusCode, b, e
}
func waitReady(ctx context.Context, init string, cfg config.Controller) error {
	deadline := time.Now().Add(25 * time.Second)
	for time.Now().Before(deadline) {
		code, _, e := request(ctx, cfg, "GET", "/readyz", nil, "")
		if e == nil && code == 200 && active(ctx, init, name) {
			return nil
		}
		select {
		case <-ctx.Done():
			return fail("B17_SERVICE_UNAVAILABLE")
		case <-time.After(250 * time.Millisecond):
		}
	}
	return fail("B17_HTTPS_OR_SERVICE_UNAVAILABLE")
}
func initialize(ctx context.Context, o options, m intent, s *progress, cfg config.Controller) error {
	if s.Initialized {
		return nil
	}
	raw, e := admin(ctx, o)
	if e != nil {
		return e
	}
	defer clear(raw)
	code, _, _ := request(ctx, cfg, "POST", "/api/v1/auth/login", raw, "")
	if code == 204 {
		s.Initialized = true
		return save(*s)
	}
	if o.RenewBootstrap {
		if e = service(ctx, m.Init, name, "stop"); e != nil {
			return e
		}
		for n, b := range bootstrap() {
			if e = replace(etc+"/keys/"+n, b, 0600, s.UID, s.GID); e != nil {
				return e
			}
			s.Materials[etc+"/keys/"+n] = hash(b)
			clear(b)
		}
		if e = save(*s); e != nil {
			return e
		}
		if e = service(ctx, m.Init, name, "start"); e != nil {
			return e
		}
		if e = waitReady(ctx, m.Init, cfg); e != nil {
			return e
		}
	}
	proof, e := private(filepath.Dir(cfg.Secure.BootstrapFile)+"/bootstrap-proof", 128, s.UID)
	if e != nil {
		return e
	}
	defer clear(proof)
	code, _, e = request(ctx, cfg, "POST", "/api/v1/auth/initialize", raw, string(proof))
	if e == nil && code == 204 {
		code, _, e = request(ctx, cfg, "POST", "/api/v1/auth/login", raw, "")
	}
	if e != nil || code != 204 {
		return fail("B17_ADMIN_INITIALIZATION_REQUIRED_OR_EXPIRED")
	}
	s.Initialized = true
	return save(*s)
}
func materialHashes(cfg config.Controller, s *progress, skipBootstrap bool) error {
	paths := []string{cfg.Secure.TLSCertFile, cfg.Secure.TLSKeyFile, cfg.Secure.WebCAFile, cfg.Secure.KeyFiles[cfg.Secure.CurrentKeyID]}
	if !skipBootstrap {
		paths = append(paths, cfg.Secure.BootstrapFile, filepath.Dir(cfg.Secure.BootstrapFile)+"/bootstrap-proof")
	}
	if s.Materials == nil {
		s.Materials = map[string]string{}
	}
	for _, p := range paths {
		if !strings.HasPrefix(p, etc+"/") {
			return conflict
		}
		b, e := private(p, 1<<20, s.UID)
		if e != nil {
			return e
		}
		v := hash(b)
		clear(b)
		if prev := s.Materials[p]; prev != "" && prev != v {
			return conflict
		}
		s.Materials[p] = v
	}
	return nil
}
func checkedConfig(m intent, s *progress, mark []byte, skipBootstrap bool) (config.Controller, error) {
	var zero config.Controller
	if e := accountMatches(*s); e != nil {
		return zero, e
	}
	if e := installed(*s, mark); e != nil {
		return zero, e
	}
	cfg, e := cfgOwned(s)
	if e != nil {
		return cfg, e
	}
	if cfg.Secure.BootstrapFile != etc+"/keys/bootstrap.json" || cfg.Secure.CurrentKeyID != "service-v1" {
		return cfg, conflict
	}
	if !reflect.DeepEqual(makeConfig(m.Policy, filepath.Dir(cfg.Secure.TLSCertFile), cfg.Secure.BootstrapFile), cfg) {
		return cfg, conflict
	}
	if e = materialHashes(cfg, s, skipBootstrap); e != nil {
		return cfg, e
	}
	if e = validateService(context.Background(), m.Init, name, template(m.Init)); e != nil {
		return cfg, e
	}
	return cfg, nil
}
func template(init string) []byte {
	if init == "systemd" {
		return systemdTemplate
	}
	return openrcTemplate
}
func approve(o options, p policy) error {
	if o.Approve {
		return nil
	}
	f, e := os.OpenFile("/dev/tty", os.O_RDWR, 0)
	if e != nil {
		return fail("B17_LOCAL_APPROVAL_REQUIRED")
	}
	defer f.Close()
	fmt.Fprintf(f, "TLS mode: %s; approved Web CA DER SHA256 (import): %s\n", o.TLSMode, o.CASHA)
	fmt.Fprintf(f, "Controller service %s, user %s; config %s; state %s\nPublic policy: %sType APPROVE: ", name, name, cfgPath, stateDir, encode(p))
	line, e := bufio.NewReader(io.LimitReader(f, 64)).ReadString('\n')
	if e != nil || line != "APPROVE\n" {
		return fail("B17_LOCAL_APPROVAL_REQUIRED")
	}
	return nil
}
func installController(ctx context.Context, o options, p *product.Package, controller []byte, addonHash, init string) (intent, progress, config.Controller, error) {
	var m intent
	var s progress
	var cfg config.Controller
	_, e := os.Lstat(etc)
	fresh := errors.Is(e, os.ErrNotExist)
	if fresh {
		policy, e := makePolicy(o, init)
		if e != nil {
			return m, s, cfg, e
		}
		if o.TLSMode != "local" && o.TLSMode != "import" {
			return m, s, cfg, fail("B17_TLS_MODE_REQUIRED")
		}
		if o.TLSMode == "import" {
			files, e := imported(o, policy)
			if e != nil {
				return m, s, cfg, e
			}
			for _, b := range files {
				clear(b)
			}
		}
		if e = initialCollision(ctx, init); e != nil {
			return m, s, cfg, e
		}
		if o.Role == "both" {
			if _, e := os.Lstat("/etc/meshstrata-node"); !errors.Is(e, os.ErrNotExist) {
				return m, s, cfg, fail("B17_EXISTING_NODE_REQUIRES_EXPLICIT_RESUME")
			}
		}
		if e = preflightPorts(policy); e != nil {
			return m, s, cfg, e
		}
		if e = space(int64(len(controller)) + (48 << 20)); e != nil {
			return m, s, cfg, e
		}
		if e = approve(o, policy); e != nil {
			return m, s, cfg, e
		}
		m = intent{"meshstrata.controller-install.v1", productDigest, addonHash, init, policy}
		if e = ownedDir(etc, 0755, 0, 0, encode(m)); e != nil {
			return m, s, cfg, e
		}
	} else {
		m, s, _, e = load()
		if e != nil {
			return m, s, cfg, e
		}
		if m.Product != productDigest || m.Addon != addonHash || m.Init != init {
			return m, s, cfg, conflict
		}
		if o.Origin != "" || o.Listen != "" || o.ControlOrigin != "" || o.ControlListen != "" || len(o.Canary) > 0 {
			policy, e := makePolicy(o, init)
			if e != nil || !reflect.DeepEqual(policy, m.Policy) {
				return m, s, cfg, conflict
			}
		}
	}
	mark := encode(m)
	if !fresh {
		m, s, mark, e = load()
		if e != nil {
			return m, s, cfg, e
		}
	}
	uid, gid, e := account(ctx, init)
	if e != nil {
		return m, s, cfg, e
	}
	if s.UID != 0 && (s.UID != uid || s.GID != gid) {
		return m, s, cfg, conflict
	}
	s.UID = uid
	s.GID = gid
	s.Contract = "meshstrata.controller-install-state.v1"
	if e = save(s); e != nil {
		return m, s, cfg, e
	}
	for _, d := range []struct {
		path     string
		mode     os.FileMode
		uid, gid int
	}{{binDir, 0755, 0, 0}, {stateDir, 0700, uid, gid}} {
		if e = ownedDir(d.path, d.mode, d.uid, d.gid, mark); e != nil {
			return m, s, cfg, e
		}
	}
	if e = writeNew(executable, controller, 0755, 0, 0); e != nil {
		return m, s, cfg, e
	}
	if _, err := os.Lstat(etc + "/keys"); errors.Is(err, os.ErrNotExist) {
		files, e := newMaterial(o, m.Policy)
		if e != nil {
			return m, s, cfg, e
		}
		defer func() {
			for _, b := range files {
				clear(b)
			}
		}()
		if e = materialDir(etc+"/keys", files, s, mark); e != nil {
			return m, s, cfg, e
		}
	} else if err != nil {
		return m, s, cfg, err
	}
	if e = ownedDir(etc+"/keys", 0700, uid, gid, mark); e != nil {
		return m, s, cfg, e
	}
	if s.ConfigHash == "" {
		cfg = makeConfig(m.Policy, etc+"/keys", etc+"/keys/bootstrap.json")
		raw := encode(cfg)
		if e = writeNew(cfgPath, raw, 0644, 0, 0); e != nil {
			return m, s, cfg, e
		}
		s.ConfigHash = hash(raw)
		if e = materialHashes(cfg, &s, false); e != nil {
			return m, s, cfg, e
		}
		if e = save(s); e != nil {
			return m, s, cfg, e
		}
	}
	mode := os.FileMode(0644)
	if init == "openrc" {
		mode = 0755
	}
	if e = writeNew(unitPath(init, name), template(init), mode, 0, 0); e != nil {
		return m, s, cfg, e
	}
	if init == "systemd" {
		if e = quiet(ctx, "systemctl", "daemon-reload"); e != nil {
			return m, s, cfg, e
		}
	}
	cfg, e = checkedConfig(m, &s, mark, o.RenewBootstrap && !s.Initialized)
	if e != nil {
		return m, s, cfg, e
	}
	if e = child(ctx, s, "check-config", "-config", cfgPath); e != nil {
		return m, s, cfg, e
	}
	if e = service(ctx, init, name, "enable"); e != nil {
		return m, s, cfg, e
	}
	if e = service(ctx, init, name, "start"); e != nil {
		return m, s, cfg, e
	}
	if e = waitReady(ctx, init, cfg); e != nil {
		return m, s, cfg, e
	}
	if e = initialize(ctx, o, m, &s, cfg); e != nil {
		return m, s, cfg, e
	}
	return m, s, cfg, nil
}
func nodeOwned(ctx context.Context, m intent, s progress, p *product.Package) error {
	if s.NodeID == "" {
		return fail("B17_NODE_NOT_ENROLLED")
	}
	raw, _, e := plain("/etc/meshstrata-node/agent.json", 65536)
	if e != nil {
		return e
	}
	var cfg config.Agent
	if json.Unmarshal(raw, &cfg) != nil || cfg.Control == nil || cfg.Control.NodeID != s.NodeID || cfg.Control.ControllerURL != m.Policy.ControlOrigin || cfg.StateDir != "/var/lib/meshstrata-node" {
		return conflict
	}
	mark, _, e := plain("/etc/meshstrata-node/"+".meshstrata-installer", 16384)
	if e != nil {
		return e
	}
	var owned struct{ Contract, Package, Config, CA, Init string }
	if json.Unmarshal(mark, &owned) != nil || owned.Contract != "meshstrata.node-install.v1" || owned.Package != productDigest || owned.Config != hash(raw) || owned.Init != m.Init {
		return conflict
	}
	ca, _, e := plain(cfg.Control.CAFile, 65536)
	if e != nil || hash(ca) != owned.CA {
		return conflict
	}
	for _, n := range []string{"meshstrata-agent", "meshstrata-controller", "mihomo"} {
		b, st, e := plain("/opt/meshstrata-node/"+n, 64<<20)
		if e != nil || hash(b) != hash(p.Files[n]) || st.Sys().(*syscall.Stat_t).Uid != 0 {
			return conflict
		}
	}
	tpl := p.Files["meshstrata-node.service"]
	if m.Init == "openrc" {
		tpl = p.Files["meshstrata-node.openrc"]
	}
	return validateService(ctx, m.Init, "meshstrata-node", tpl)
}
func installNode(ctx context.Context, o options, m intent, s *progress, p *product.Package) (any, error) {
	if o.NodeInput == "" {
		if s.NodeInstalled {
			if e := nodeOwned(ctx, m, *s, p); e != nil {
				return nil, e
			}
			if !active(ctx, m.Init, "meshstrata-node") {
				if e := service(ctx, m.Init, "meshstrata-node", "start"); e != nil {
					return nil, e
				}
			}
			if e := nodeHealth(ctx, m, *s, p); e != nil {
				return nil, e
			}
			return map[string]any{"state": "both_installed", "controller_installed": true, "controller_initialized": s.Initialized, "node_installed": true, "business_ready": "requires_current_observation"}, nil
		}
		return map[string]any{"state": "node_setup_required", "controller_installed": true, "controller_initialized": s.Initialized, "node_installed": false, "web_origin": m.Policy.Origin}, nil
	}
	f, e := os.OpenFile(o.NodeInput, os.O_RDONLY|syscall.O_NOFOLLOW|syscall.O_NONBLOCK, 0)
	if e != nil {
		return nil, fail("B17_NODE_INPUT_REQUIRED")
	}
	raw, e := protectedInput(f, 256<<10)
	f.Close()
	if e != nil {
		return nil, e
	}
	defer clear(raw)
	var in struct {
		Contract        string            `json:"contract"`
		Plan            control.SetupPlan `json:"plan"`
		EnrollmentToken string            `json:"enrollment_token"`
	}
	if control.DecodeSetupJSON(raw, &in) != nil || in.Contract != control.SetupContract || !in.Plan.Valid() {
		return nil, fail("B17_NODE_INPUT_INVALID")
	}
	if s.NodeID != "" && s.NodeID != string(in.Plan.NodeID) {
		return nil, conflict
	}
	if o.NodeCA == "" || o.NodeCASHA == "" || o.API == "" {
		return nil, fail("B17_NODE_TRUST_REQUIRED")
	}
	s.NodeID = string(in.Plan.NodeID)
	if e = save(*s); e != nil {
		return nil, e
	}
	tmp, e := os.MkdirTemp("/tmp", "b17-node-installer-")
	if e != nil {
		return nil, e
	}
	defer os.RemoveAll(tmp)
	path := tmp + "/installer"
	if e = os.WriteFile(path, p.Files["meshstrata-installer"], 0700); e != nil {
		return nil, e
	}
	args := []string{"--bundle", o.Product, "--trust-key", o.ProductKey, "--trust-key-sha256", productKey, "--installer-sha256", hash(p.Files["meshstrata-installer"]), "--controller", m.Policy.ControlOrigin, "--ca-file", o.NodeCA, "--ca-fingerprint", o.NodeCASHA, "--api-endpoint", o.API, "--input-stdin"}
	for _, x := range o.ProtectEndpoints {
		args = append(args, "--protect-endpoint", x)
	}
	for _, x := range o.ProtectNetworks {
		args = append(args, "--protect-network", x)
	}
	for _, x := range o.ProtectInterfaces {
		args = append(args, "--protect-interface", x)
	}
	if o.Approve {
		args = append(args, "--approve-local-policy")
	}
	c := exec.CommandContext(ctx, path, args...)
	c.Env = []string{"PATH=/usr/sbin:/usr/bin:/sbin:/bin", "LANG=C"}
	c.Stdin = bytes.NewReader(raw)
	var out strings.Builder
	c.Stdout = &out
	c.Stderr = os.Stderr
	if c.Run() != nil {
		return nil, fail("B17_NODE_SETUP_PENDING_OR_FAILED")
	}
	if e = nodeOwned(ctx, m, *s, p); e != nil {
		return nil, e
	}
	var result any
	if json.Unmarshal([]byte(out.String()), &result) != nil {
		return nil, fail("B17_NODE_SETUP_PENDING_OR_FAILED")
	}
	s.NodeInstalled = true
	if e = save(*s); e != nil {
		return nil, e
	}
	return map[string]any{"state": "both_installed", "controller_installed": true, "controller_initialized": s.Initialized, "node_installed": true, "node": result, "business_ready": "requires_explicit_setup_apply_and_current_observation"}, nil
}
func renewTLS(ctx context.Context, o options, m intent, s *progress, cfg config.Controller, mark []byte) error {
	o.TLSMode = "import"
	if e := approve(o, m.Policy); e != nil {
		return e
	}
	files, e := imported(o, m.Policy)
	if e != nil {
		return e
	}
	defer func() {
		for _, b := range files {
			clear(b)
		}
	}()
	dir := etc + "/web-" + fmt.Sprintf("%x", random(8))
	if e = materialDir(dir, files, *s, mark); e != nil {
		return e
	}
	for n, b := range files {
		s.Materials[dir+"/"+n] = hash(b)
	}
	next := makeConfig(m.Policy, dir, cfg.Secure.BootstrapFile)
	if e = service(ctx, m.Init, name, "stop"); e != nil {
		return e
	}
	s.PendingConfig = encode(next)
	if e = save(*s); e != nil {
		return e
	}
	cfg, e = cfgOwned(s)
	if e != nil {
		return e
	}
	if e = child(ctx, *s, "check-config", "-config", cfgPath); e != nil {
		return e
	}
	if e = service(ctx, m.Init, name, "start"); e != nil {
		return e
	}
	return waitReady(ctx, m.Init, cfg)
}
func status(ctx context.Context, m intent, s progress, cfg config.Controller, p *product.Package) map[string]any {
	out := map[string]any{"controller_service": name, "controller_active": active(ctx, m.Init, name), "administrator_initialized": s.Initialized, "web_origin": m.Policy.Origin, "control_origin": m.Policy.ControlOrigin, "state_dir": stateDir, "config": cfgPath, "product_digest": productDigest}
	ca, e := private(cfg.Secure.WebCAFile, 1<<20, s.UID)
	if e == nil {
		if cert, e := pki.ParseCertificate(ca); e == nil {
			out["web_ca_der_sha256"] = pki.Fingerprint(cert)
			out["web_ca_file"] = cfg.Secure.WebCAFile
		}
	}
	cert, _, e := plain(cfg.Secure.TLSCertFile, 1<<20)
	if e == nil {
		block, _ := pem.Decode(cert)
		if block != nil {
			if leaf, e := x509.ParseCertificate(block.Bytes); e == nil {
				out["web_tls_not_after"] = leaf.NotAfter
				out["web_tls_expires_within_14_days"] = time.Until(leaf.NotAfter) < 14*24*time.Hour
			}
		}
	}
	code, body, e := request(ctx, cfg, "GET", "/readyz", nil, "")
	if e == nil && code == 200 {
		var v any
		_ = json.Unmarshal(body, &v)
		out["controller_health"] = v
		out["controller_https_ready"] = true
	} else {
		out["controller_https_ready"] = false
	}
	if s.NodeID != "" {
		if e = nodeOwned(ctx, m, s, p); e == nil {
			out["node_owned"] = true
			out["node_active"] = active(ctx, m.Init, "meshstrata-node")
		} else {
			out["node_owned"] = false
			out["node_error"] = "B17_NODE_OWNERSHIP_CONFLICT"
		}
	}
	return out
}
func lifecycle(ctx context.Context, o options, action string, m intent, s progress, cfg config.Controller, p *product.Package) error {
	if o.Component != "controller" && o.Component != "node" && o.Component != "both" {
		return fail("B17_COMPONENT_INVALID")
	}
	components := []string{o.Component}
	if o.Component == "both" {
		components = []string{"controller", "node"}
		if action == "stop" {
			components = []string{"node", "controller"}
		}
	}
	for _, component := range components {
		svc := name
		if component == "node" {
			if e := nodeOwned(ctx, m, s, p); e != nil {
				return e
			}
			svc = "meshstrata-node"
		}
		if e := service(ctx, m.Init, svc, action); e != nil {
			return e
		}
		if action != "stop" {
			if component == "controller" {
				if e := waitReady(ctx, m.Init, cfg); e != nil {
					return e
				}
			} else {
				deadline := time.Now().Add(20 * time.Second)
				healthy := false
				for time.Now().Before(deadline) {
					c := exec.CommandContext(ctx, "su", "-s", "/bin/sh", "meshstrata-node", "-c", "exec /opt/meshstrata-node/meshstrata-agent healthcheck -config /etc/meshstrata-node/agent.json")
					if c.Run() == nil && active(ctx, m.Init, svc) {
						healthy = true
						break
					}
					time.Sleep(250 * time.Millisecond)
				}
				if !healthy {
					return fail("B17_NODE_HEALTH_UNAVAILABLE")
				}
			}
		} else if active(ctx, m.Init, svc) {
			return fail("B17_SERVICE_UNAVAILABLE")
		}
	}
	return nil
}
func run() int {
	syscall.Umask(0077)
	_ = os.Setenv("PATH", "/usr/sbin:/usr/bin:/sbin:/bin")
	if len(os.Args) < 2 {
		fmt.Fprintln(os.Stderr, "usage: service verify|check-input|install|initialize|status|health|start|stop|restart|renew-web-tls|recovery-keygen|backup|restore [flags]")
		return 2
	}
	action := os.Args[1]
	o := options{}
	f := flag.NewFlagSet("meshstrata-service "+action, flag.ContinueOnError)
	f.StringVar(&o.Addon, "addon-dir", "", "signed service addon directory")
	f.StringVar(&o.AddonKey, "addon-trust-key", "", "independently approved addon public key")
	f.StringVar(&o.AddonSHA, "addon-trust-key-sha256", "", "approved addon public key file SHA256")
	f.StringVar(&o.Product, "product-dir", "", "fixed B16 roles/node directory")
	f.StringVar(&o.ProductKey, "product-trust-key", "", "approved B16 public key")
	f.StringVar(&o.ProductSHA, "product-trust-key-sha256", "", "approved B16 public key SHA256")
	f.StringVar(&o.Delta, "controller-delta-dir", "", "exact separately signed egress-recovery-v1 directory")
	f.StringVar(&o.DeltaKey, "controller-delta-trust-key", "", "independently approved fixed Controller delta public key")
	f.StringVar(&o.DeltaSHA, "controller-delta-trust-key-sha256", "", "fixed Controller delta key file SHA256")
	f.StringVar(&o.RecoveryDir, "recovery-dir", "", "unchanged B16 roles/recovery directory")
	f.StringVar(&o.RecoveryKey, "recovery-trust-key", "", "independently approved B16 recovery public key")
	f.StringVar(&o.RecoverySHA, "recovery-trust-key-sha256", "", "fixed B16 recovery key file SHA256")
	f.StringVar(&o.BackupKey, "key-file", "", "separately held recovery secret; never argv contents")
	f.StringVar(&o.BackupOutput, "output", "", "new encrypted archive or new recovery key")
	f.StringVar(&o.BackupInput, "input", "", "encrypted archive for this exact composite profile")
	f.StringVar(&o.RestoreTarget, "target", "", "new nonexistent isolated recovery root")
	f.Var(&o.AgentConfigs, "agent-config", "optional selected local B16 Agent config for composite cold backup")
	f.BoolVar(&o.Stopped, "ack-services-stopped", false, "selected services and owned runtime stopped")
	f.BoolVar(&o.SnapshotBoundary, "ack-snapshot-boundary", false, "reconcile post-snapshot changes before reopening")
	f.BoolVar(&o.OriginalNodePaths, "ack-original-node-paths", false, "restore node images only at original paths on empty isolated targets")
	f.StringVar(&o.Role, "role", "controller-only", "controller-only or both")
	f.StringVar(&o.Component, "component", "controller", "controller/node/both lifecycle selection")
	f.StringVar(&o.Platform, "platform", "", "check-input only: systemd/openrc policy validation")
	f.StringVar(&o.Origin, "public-origin", "", "management HTTPS origin")
	f.StringVar(&o.Listen, "listen", "", "numeric web listen IP:port")
	f.StringVar(&o.ControlOrigin, "control-origin", "", "management mTLS origin")
	f.StringVar(&o.ControlListen, "control-listen", "", "numeric control listen IP:port")
	f.Var(&o.Canary, "canary", "approved numeric target IP:port, repeatable")
	f.Var(&o.Names, "server-name", "explicit additional TLS DNS/IP, repeatable")
	f.StringVar(&o.TLSMode, "tls-mode", "", "local short-lived TLS or import")
	f.StringVar(&o.Cert, "tls-cert-file", "", "approved Web leaf/chain PEM")
	f.StringVar(&o.Key, "tls-key-file", "", "private Web key PEM")
	f.StringVar(&o.CA, "web-ca-file", "", "approved Web CA PEM")
	f.StringVar(&o.CASHA, "web-ca-fingerprint", "", "independently approved Web CA DER SHA256")
	f.BoolVar(&o.Approve, "approve-local-policy", false, "explicitly approve displayed public local policy")
	f.BoolVar(&o.AdminStdin, "admin-input-stdin", false, "restricted existing username/password JSON stdin; otherwise hidden tty")
	f.BoolVar(&o.RenewBootstrap, "renew-bootstrap", false, "explicitly refresh an unreceipted local bootstrap proof; no administrator reset")
	f.StringVar(&o.NodeInput, "node-input", "", "page-generated bounded0600 setup input on same host")
	f.StringVar(&o.NodeCA, "node-ca-file", "", "approved control CA PEM")
	f.StringVar(&o.NodeCASHA, "node-ca-fingerprint", "", "approved control CA DER SHA256")
	f.StringVar(&o.API, "api-endpoint", "", "numeric API IP:port protected by node installer")
	f.Var(&o.ProtectEndpoints, "protect-endpoint", "additional protected IP:port")
	f.Var(&o.ProtectNetworks, "protect-network", "additional protected CIDR")
	f.Var(&o.ProtectInterfaces, "protect-interface", "additional protected interface")
	if f.Parse(os.Args[2:]) != nil || f.NArg() != 0 {
		return 2
	}
	if o.Role != "controller-only" && o.Role != "both" {
		fmt.Fprintln(os.Stderr, "B17_ROLE_UNSUPPORTED")
		return 2
	}
	for _, s := range []*string{&o.Addon, &o.AddonKey, &o.Product, &o.ProductKey, &o.Cert, &o.Key, &o.CA, &o.NodeInput, &o.NodeCA, &o.Delta, &o.DeltaKey, &o.RecoveryDir, &o.RecoveryKey, &o.BackupKey, &o.BackupOutput, &o.BackupInput, &o.RestoreTarget} {
		if *s != "" {
			a, e := filepath.Abs(*s)
			if e != nil {
				return 2
			}
			*s = a
		}
	}
	ctx, cancel := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer cancel()
	_, digest, e := verifyAddon(o)
	if e != nil {
		fmt.Fprintln(os.Stderr, e)
		return 1
	}
	p, e := verifyProduct(o)
	if e != nil {
		fmt.Fprintln(os.Stderr, e)
		return 1
	}
	controller, e := verifyController(o)
	if e != nil {
		fmt.Fprintln(os.Stderr, e)
		return 1
	}
	recovery, e := verifyRecovery(o)
	if e != nil {
		fmt.Fprintln(os.Stderr, e)
		return 1
	}
	if action == "recovery-keygen" || action == "backup" || action == "restore" {
		if e = recoveryAction(ctx, o, action, digest, controller, recovery); e != nil {
			fmt.Fprintln(os.Stderr, e)
			return 1
		}
		return 0
	}
	result := any(map[string]any{"addon_verified": true, "product_verified": true, "controller_delta_verified": true, "recovery_verified": true, "profile": "b16-egress-controller-v1", "product_digest": productDigest, "controller_sha256": controllerHash})
	code := 0
	if action == "verify" {
		_ = json.NewEncoder(os.Stdout).Encode(result)
		return 0
	}
	if action == "check-input" {
		if o.Platform != "systemd" && o.Platform != "openrc" {
			e = fail("B17_PLATFORM_REQUIRED_FOR_CHECK")
		} else {
			_, e = makePolicy(o, o.Platform)
		}
		if e == nil && o.TLSMode == "import" {
			policy, _ := makePolicy(o, o.Platform)
			_, e = imported(o, policy)
		}
		if e != nil {
			fmt.Fprintln(os.Stderr, e)
			return 1
		}
		_ = json.NewEncoder(os.Stdout).Encode(map[string]any{"policy_valid": true, "mutated": false})
		return 0
	}
	if os.Geteuid() != 0 {
		fmt.Fprintln(os.Stderr, "B17_ROOT_REQUIRED")
		return 1
	}
	if o.Platform != "" {
		fmt.Fprintln(os.Stderr, "B17_PLATFORM_OVERRIDE_DENIED")
		return 1
	}
	init, e := platform()
	if e != nil {
		fmt.Fprintln(os.Stderr, e)
		return 1
	}
	mutating := action != "status" && action != "health"
	var opLock *os.File
	if mutating {
		opLock, e = operationLock()
		if e != nil {
			fmt.Fprintln(os.Stderr, e)
			return 1
		}
		defer opLock.Close()
	}
	var m intent
	var s progress
	var cfg config.Controller
	if action == "install" {
		m, s, cfg, e = installController(ctx, o, p, controller, digest, init)
		if e == nil {
			if o.Role == "both" {
				result, e = installNode(ctx, o, m, &s, p)
				if e == nil && o.NodeInput == "" && !s.NodeInstalled {
					code = 3
				}
			} else {
				result = status(ctx, m, s, cfg, p)
				result.(map[string]any)["state"] = "controller_installed"
			}
		}
	} else {
		var mark []byte
		m, s, mark, e = load()
		if e == nil && (m.Product != productDigest || m.Addon != digest || m.Init != init) {
			e = conflict
		}
		if e == nil && !mutating && len(s.PendingConfig) > 0 {
			e = fail("B17_PENDING_CONFIGURATION_RETRY_START")
		}
		if e == nil {
			cfg, e = checkedConfig(m, &s, mark, o.RenewBootstrap && !s.Initialized)
		}
		if e == nil {
			switch action {
			case "status":
				result = status(ctx, m, s, cfg, p)
			case "health":
				result = status(ctx, m, s, cfg, p)
				if o.Component == "controller" || o.Component == "both" {
					if !result.(map[string]any)["controller_https_ready"].(bool) || !active(ctx, init, name) {
						e = fail("B17_HTTPS_OR_SERVICE_UNAVAILABLE")
					}
				}
				if o.Component == "node" || o.Component == "both" {
					if e == nil {
						e = nodeHealth(ctx, m, s, p)
					}
				}
				if o.Component != "controller" && o.Component != "node" && o.Component != "both" {
					e = fail("B17_COMPONENT_INVALID")
				}
			case "initialize":
				e = initialize(ctx, o, m, &s, cfg)
				result = status(ctx, m, s, cfg, p)
			case "start", "stop", "restart":
				e = lifecycle(ctx, o, action, m, s, cfg, p)
				result = status(ctx, m, s, cfg, p)
			case "renew-web-tls":
				e = renewTLS(ctx, o, m, &s, cfg, mark)
				if e == nil {
					cfg, _ = config.LoadController(cfgPath)
					result = status(ctx, m, s, cfg, p)
				}
			default:
				e = fail("B17_ACTION_UNSUPPORTED")
			}
		}
	}
	if e != nil {
		fmt.Fprintln(os.Stderr, e)
		return 1
	}
	if e = json.NewEncoder(os.Stdout).Encode(result); e != nil {
		return 1
	}
	return code
}
func main() { os.Exit(run()) }
func operationLock() (*os.File, error) {
	path := "/run/meshstrata-controller-install.lock"
	if ancestors(path) != nil {
		return nil, conflict
	}
	f, e := os.OpenFile(path, os.O_CREATE|os.O_RDWR|syscall.O_NOFOLLOW, 0600)
	if e != nil {
		return nil, e
	}
	st, e := f.Stat()
	if e != nil || !st.Mode().IsRegular() || st.Mode().Perm() != 0600 || st.Sys().(*syscall.Stat_t).Uid != 0 || st.Sys().(*syscall.Stat_t).Nlink != 1 || unix.Flock(int(f.Fd()), unix.LOCK_EX|unix.LOCK_NB) != nil {
		f.Close()
		return nil, fail("B17_INSTALL_BUSY")
	}
	return f, nil
}
func nodeHealth(ctx context.Context, m intent, s progress, p *product.Package) error {
	if e := nodeOwned(ctx, m, s, p); e != nil {
		return e
	}
	if !active(ctx, m.Init, "meshstrata-node") {
		return fail("B17_NODE_HEALTH_UNAVAILABLE")
	}
	u, e := user.Lookup("meshstrata-node")
	if e != nil {
		return conflict
	}
	uid, e := strconv.Atoi(u.Uid)
	if e != nil || uid <= 0 || u.HomeDir != "/var/lib/meshstrata-node" {
		return conflict
	}
	gid, e := strconv.Atoi(u.Gid)
	if e != nil || gid <= 0 {
		return conflict
	}
	ctx, cancel := context.WithTimeout(ctx, 5*time.Second)
	defer cancel()
	cmd := exec.CommandContext(ctx, "/opt/meshstrata-node/meshstrata-agent", "healthcheck", "-config", "/etc/meshstrata-node/agent.json")
	cmd.Env = []string{"PATH=/usr/sbin:/usr/bin:/sbin:/bin", "LANG=C", "HOME=/var/lib/meshstrata-node"}
	cmd.SysProcAttr = &syscall.SysProcAttr{Credential: &syscall.Credential{Uid: uint32(uid), Gid: uint32(gid)}, Pdeathsig: syscall.SIGTERM}
	if cmd.Run() != nil {
		return fail("B17_NODE_HEALTH_UNAVAILABLE")
	}
	return nil
}
func accountMatches(s progress) error {
	u, e := user.Lookup(name)
	if e != nil || u.Uid != strconv.Itoa(s.UID) || u.Gid != strconv.Itoa(s.GID) || u.HomeDir != stateDir {
		return conflict
	}
	ids, e := u.GroupIds()
	if e != nil {
		return conflict
	}
	for _, gid := range ids {
		if gid != u.Gid {
			return conflict
		}
	}
	b, e := os.ReadFile("/etc/passwd")
	if e != nil {
		return conflict
	}
	for _, line := range strings.Split(string(b), "\n") {
		v := strings.Split(line, ":")
		if len(v) == 7 && v[0] == name && v[6] == "/sbin/nologin" {
			return nil
		}
	}
	return conflict
}
func parseCA(b []byte) (string, error) {
	c, e := pki.ParseCertificate(b)
	if e != nil {
		return "", e
	}
	return pki.Fingerprint(c), nil
}
