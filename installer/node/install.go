package node

import (
	"bufio"
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net"
	"net/netip"
	"net/url"
	"os"
	"os/exec"
	"os/user"
	"path/filepath"
	"reflect"
	"slices"
	"strconv"
	"strings"
	"syscall"
	"time"

	"github.com/nicccce/meshstrata/internal/config"
	"github.com/nicccce/meshstrata/internal/control"
	"github.com/nicccce/meshstrata/internal/domain"
	"github.com/nicccce/meshstrata/internal/pki"
	"golang.org/x/sys/unix"
)

const (
	configDir       = "/etc/meshstrata-node"
	stateDir        = "/var/lib/meshstrata-node"
	binDir          = "/opt/meshstrata-node"
	serviceName     = "meshstrata-node"
	configPath      = configDir + "/agent.json"
	maintenancePath = configDir + "/meshstrata-installer"
)

var (
	ErrConflict = errors.New("INSTALL_EXISTING_RESOURCE_CONFLICT")
	ErrPolicy   = errors.New("LOCAL_POLICY_DENIED")
	ErrService  = errors.New("INSTALL_SERVICE_UNAVAILABLE")
)

func conflict(detail string) error { return fmt.Errorf("%w (%s)", ErrConflict, detail) }

type Strings []string

func (s *Strings) String() string     { return strings.Join(*s, ",") }
func (s *Strings) Set(v string) error { *s = append(*s, v); return nil }

type Options struct {
	Bundle, TrustKey, TrustSHA, InstallerSHA, Controller, CAFile, CAFingerprint, APIEndpoint string
	Endpoints, Networks, Interfaces                                                          Strings
	Approve, InputStdin, VerifyOnly                                                          bool
}
type setupInput struct {
	Contract        string            `json:"contract"`
	Plan            control.SetupPlan `json:"plan"`
	EnrollmentToken string            `json:"enrollment_token"`
}
type Result struct {
	Installed       bool                  `json:"installed"`
	ServiceRunning  bool                  `json:"service_running"`
	SetupReported   bool                  `json:"setup_reported"`
	PackageVerified bool                  `json:"package_verified"`
	BuildCommit     string                `json:"build_commit"`
	Service         string                `json:"service"`
	Receipt         *control.SetupReceipt `json:"receipt,omitempty"`
}
type intent struct {
	Contract string `json:"contract"`
	Package  string `json:"package"`
	Config   string `json:"config"`
	CA       string `json:"ca"`
	Init     string `json:"init"`
}

func encoded(v any) []byte { b, _ := json.MarshalIndent(v, "", "  "); return append(b, '\n') }
func unique[T comparable](v []T) []T {
	out := make([]T, 0, len(v))
	for _, x := range v {
		if !slices.Contains(out, x) {
			out = append(out, x)
		}
	}
	return out
}
func platform() (string, error) {
	raw, e := os.ReadFile("/etc/os-release")
	if e != nil {
		return "", ErrService
	}
	id := ""
	for line := range strings.SplitSeq(string(raw), "\n") {
		if strings.HasPrefix(line, "ID=") {
			id = strings.Trim(strings.TrimPrefix(line, "ID="), "\"'")
		}
	}
	switch id {
	case "ubuntu":
		if st, e := os.Stat("/run/systemd/system"); e != nil || !st.IsDir() {
			return "", ErrService
		}
		return "systemd", nil
	case "alpine":
		if _, e := os.Stat("/sbin/openrc-run"); e != nil {
			return "", ErrService
		}
		return "openrc", nil
	default:
		return "", errors.New("INSTALL_PLATFORM_UNSUPPORTED")
	}
}
func protectedConfig(ctx context.Context, o Options, p control.SetupPlan) (config.Agent, []byte, error) {
	var zero config.Agent
	u, e := url.Parse(o.Controller)
	if e != nil || u.Scheme != "https" || u.Host == "" || u.User != nil || u.RawQuery != "" || u.Fragment != "" || u.Opaque != "" || u.Path != "" && u.Path != "/" {
		return zero, nil, ErrPolicy
	}
	ca, e := plain(o.CAFile, 65536)
	if e != nil || len(o.CAFingerprint) != 64 {
		return zero, nil, ErrPolicy
	}
	if _, e = pki.Trust(ca, o.CAFingerprint, u.Hostname()); e != nil {
		return zero, nil, ErrPolicy
	}
	port := 443
	if u.Port() != "" {
		port, e = strconv.Atoi(u.Port())
		if e != nil || port < 1 || port > 65535 {
			return zero, nil, ErrPolicy
		}
	}
	resolveCtx, cancel := context.WithTimeout(ctx, 10*time.Second)
	defer cancel()
	addresses, e := net.DefaultResolver.LookupNetIP(resolveCtx, "ip", u.Hostname())
	if e != nil || len(addresses) == 0 {
		return zero, nil, ErrPolicy
	}
	topology := config.ProtectedTopology{LocalAddresses: []netip.Addr{}, ProtectedEndpoints: []netip.AddrPort{}, ProtectedNetworks: []netip.Prefix{netip.MustParsePrefix("198.18.0.0/16")}, ProtectedInterfaces: []string{}}
	for _, a := range addresses {
		if a.IsUnspecified() || a.IsMulticast() {
			return zero, nil, ErrPolicy
		}
		topology.ProtectedEndpoints = append(topology.ProtectedEndpoints, netip.AddrPortFrom(a.Unmap(), uint16(port)))
	}
	for _, s := range append([]string{o.APIEndpoint}, o.Endpoints...) {
		ep, e := netip.ParseAddrPort(s)
		if e != nil || ep.Port() == 0 || ep.Addr().IsMulticast() {
			return zero, nil, ErrPolicy
		}
		topology.ProtectedEndpoints = append(topology.ProtectedEndpoints, ep)
	}
	for _, s := range o.Networks {
		n, e := netip.ParsePrefix(s)
		if e != nil || n != n.Masked() {
			return zero, nil, ErrPolicy
		}
		topology.ProtectedNetworks = append(topology.ProtectedNetworks, n)
	}
	interfaces, e := net.Interfaces()
	if e != nil {
		return zero, nil, ErrPolicy
	}
	for _, it := range interfaces {
		topology.ProtectedInterfaces = append(topology.ProtectedInterfaces, it.Name)
		addrs, e := it.Addrs()
		if e != nil {
			return zero, nil, ErrPolicy
		}
		for _, a := range addrs {
			p, e := netip.ParsePrefix(a.String())
			if e != nil {
				return zero, nil, ErrPolicy
			}
			topology.LocalAddresses = append(topology.LocalAddresses, p.Addr().Unmap())
		}
	}
	for _, name := range o.Interfaces {
		if len(name) == 0 || len(name) > 15 || strings.ContainsAny(name, " /\n\r\t") {
			return zero, nil, ErrPolicy
		}
		topology.ProtectedInterfaces = append(topology.ProtectedInterfaces, name)
	}
	slices.SortFunc(topology.LocalAddresses, func(a, b netip.Addr) int { return a.Compare(b) })
	slices.SortFunc(topology.ProtectedEndpoints, func(a, b netip.AddrPort) int { return a.Compare(b) })
	slices.SortFunc(topology.ProtectedNetworks, func(a, b netip.Prefix) int { return strings.Compare(a.String(), b.String()) })
	slices.Sort(topology.ProtectedInterfaces)
	topology.LocalAddresses = unique(topology.LocalAddresses)
	topology.ProtectedEndpoints = unique(topology.ProtectedEndpoints)
	topology.ProtectedNetworks = unique(topology.ProtectedNetworks)
	topology.ProtectedInterfaces = unique(topology.ProtectedInterfaces)
	digest := Hash([]byte("meshstrata.node.material.v1:" + string(p.NodeID)))
	cfg := config.Agent{Common: config.Common{StateDir: stateDir, LogLevel: "warn"}, Control: &config.AgentControl{Mode: "runtime", ControllerURL: strings.TrimRight(o.Controller, "/"), CAFile: configDir + "/trust/controller-ca.pem", CAFingerprint: o.CAFingerprint, NodeID: string(p.NodeID)}, Runtime: &config.AgentRuntime{EnableV2: true, MihomoBinary: binDir + "/mihomo", Materials: []control.LocalMaterial{}, Setup: &config.SetupPolicy{Choices: p.Choices, Material: control.LocalMaterial{ID: domain.ID("material_" + digest[:32]), Purpose: "reality_private_key"}}, Provisioning: &config.Provisioning{Sockets: []control.PinnedSocketSpecV2{}, Targets: []config.ProvisionedTarget{}, Topology: topology, EgressProbes: []netip.AddrPort{netip.AddrPortFrom(netip.MustParseAddr(p.Choices.Canary.Host), p.Choices.Canary.Port)}}}}
	return cfg, ca, nil
}
func approve(o Options, cfg config.Agent, w io.Writer) error {
	fmt.Fprintln(w, "Approve the complete public setup choices, trust and local protection policy:")
	fmt.Fprintln(w, string(encoded(cfg)))
	fmt.Fprintln(w, "Dedicated service/user: meshstrata-node; binaries: /opt/meshstrata-node; private state: /var/lib/meshstrata-node. Controller canary allowlist is independently required.")
	if o.Approve {
		return nil
	}
	tty, e := os.OpenFile("/dev/tty", os.O_RDWR, 0)
	if e != nil {
		return errors.New("INSTALL_LOCAL_APPROVAL_REQUIRED")
	}
	defer tty.Close()
	fmt.Fprint(tty, "Type APPROVE to install this exact local policy: ")
	line, e := bufio.NewReader(io.LimitReader(tty, 64)).ReadString('\n')
	if e != nil || line != "APPROVE\n" {
		return errors.New("INSTALL_LOCAL_APPROVAL_REQUIRED")
	}
	return nil
}

// safePath rejects symlink components and untrusted writable ancestors. The final
// owner and mode are separately checked for each persistent file/directory.
func safePath(path string) error { return safePathFor(path, 0) }
func safePathFor(path string, uid int) error {
	if !filepath.IsAbs(path) || filepath.Clean(path) != path {
		return conflict(path)
	}
	for p := filepath.Dir(path); ; p = filepath.Dir(p) {
		st, e := os.Lstat(p)
		if e != nil || !st.IsDir() || st.Mode()&0022 != 0 || (st.Sys().(*syscall.Stat_t).Uid != 0 && st.Sys().(*syscall.Stat_t).Uid != uint32(uid)) {
			return conflict(p)
		}
		if p == "/" {
			break
		}
	}
	return nil
}
func syncDir(path string) error {
	f, e := os.Open(path)
	if e != nil {
		return e
	}
	defer f.Close()
	return f.Sync()
}

// createFile uses an fsynced same-directory temporary file and RENAME_NOREPLACE.
// Existing files must match exactly; no overwrite is ever performed.
func createFile(path string, data []byte, mode os.FileMode, uid, gid int) error {
	if e := safePathFor(path, uid); e != nil {
		return e
	}
	if st, e := os.Lstat(path); e == nil {
		b, e := plain(path, int64(len(data)))
		s := st.Sys().(*syscall.Stat_t)
		if e != nil || !st.Mode().IsRegular() || st.Mode().Perm() != mode || s.Uid != uint32(uid) || s.Gid != uint32(gid) || s.Nlink != 1 || !bytes.Equal(b, data) {
			return conflict(path)
		}
		return nil
	} else if !errors.Is(e, os.ErrNotExist) {
		return conflict(path)
	}
	return writeNewFile(path, data, mode, uid, gid)
}

// writeNewFile writes into an already checked parent and never overwrites.
func writeNewFile(path string, data []byte, mode os.FileMode, uid, gid int) error {
	f, e := os.CreateTemp(filepath.Dir(path), ".meshstrata-write-")
	if e != nil {
		return e
	}
	tmp := f.Name()
	defer os.Remove(tmp)
	if e = f.Chmod(mode); e == nil {
		e = f.Chown(uid, gid)
	}
	if e == nil {
		_, e = f.Write(data)
	}
	if e == nil {
		e = f.Sync()
	}
	e = errors.Join(e, f.Close())
	if e != nil {
		return e
	}
	if e = unix.Renameat2(unix.AT_FDCWD, tmp, unix.AT_FDCWD, path, unix.RENAME_NOREPLACE); e != nil {
		return conflict(path)
	}
	return syncDir(filepath.Dir(path))
}
func ownedDir(path string, mode os.FileMode, uid, gid int, mark []byte) error {
	if e := safePathFor(path, uid); e != nil {
		return e
	}
	if st, e := os.Lstat(path); e == nil {
		s := st.Sys().(*syscall.Stat_t)
		var b []byte
		var markerErr error
		if path == stateDir {
			b = make([]byte, 4096)
			n, err := unix.Lgetxattr(path, "user.meshstrata.node-install", b)
			markerErr = err
			if err == nil {
				b = b[:n]
			}
		} else {
			b, markerErr = plain(path+"/.meshstrata-installer", 4096)
		}
		if !st.IsDir() || st.Mode().Perm() != mode || s.Uid != uint32(uid) || s.Gid != uint32(gid) || markerErr != nil || !bytes.Equal(b, mark) {
			if path == configDir && markerErr == nil && !bytes.Equal(b, mark) {
				return conflict(path + ": existing installation differs; run uninstall --purge --confirm before reinstalling")
			}
			return conflict(path)
		}
		return nil
	} else if !errors.Is(e, os.ErrNotExist) {
		return conflict(path)
	}
	tmp, e := os.MkdirTemp(filepath.Dir(path), ".meshstrata-dir-")
	if e != nil {
		return e
	}
	defer os.RemoveAll(tmp)
	// A's pristine state has a strict entry allowlist. Keep its installer
	// ownership proof in an xattr, and put the private CA outside that state.
	if path == stateDir {
		if e = unix.Setxattr(tmp, "user.meshstrata.node-install", mark, unix.XATTR_CREATE); e != nil {
			return e
		}
	} else {
		if e = os.WriteFile(tmp+"/.meshstrata-installer", mark, 0600); e != nil {
			return e
		}
		if e = os.Chown(tmp+"/.meshstrata-installer", uid, gid); e != nil {
			return e
		}
		f, err := os.Open(tmp + "/.meshstrata-installer")
		if err != nil {
			return err
		}
		e = f.Sync()
		f.Close()
		if e != nil {
			return e
		}
	}
	if e = os.Chown(tmp, uid, gid); e != nil {
		return e
	}
	if e = os.Chmod(tmp, mode); e != nil {
		return e
	}
	if e = syncDir(tmp); e != nil {
		return e
	}
	if e = unix.Renameat2(unix.AT_FDCWD, tmp, unix.AT_FDCWD, path, unix.RENAME_NOREPLACE); e != nil {
		return conflict(path)
	}
	return syncDir(filepath.Dir(path))
}
func accountExists() bool {
	_, u := user.Lookup(serviceName)
	_, g := user.LookupGroup(serviceName)
	return u == nil || g == nil
}
func runQuiet(ctx context.Context, name string, args ...string) error {
	c := exec.CommandContext(ctx, name, args...)
	c.Env = []string{"PATH=/usr/sbin:/usr/bin:/sbin:/bin", "LANG=C"}
	if e := c.Run(); e != nil {
		return ErrService
	}
	return nil
}
func account(ctx context.Context, init string) (uint32, uint32, error) {
	g, e := user.LookupGroup(serviceName)
	if e != nil {
		if init == "systemd" {
			e = runQuiet(ctx, "groupadd", "--system", serviceName)
		} else {
			e = runQuiet(ctx, "addgroup", "-S", serviceName)
		}
		if e != nil {
			return 0, 0, e
		}
		g, e = user.LookupGroup(serviceName)
		if e != nil {
			return 0, 0, conflict("group " + serviceName)
		}
	}
	gid, e := strconv.ParseUint(g.Gid, 10, 32)
	if e != nil || gid == 0 {
		return 0, 0, conflict("group " + serviceName)
	}
	u, e := user.Lookup(serviceName)
	if e != nil {
		if init == "systemd" {
			e = runQuiet(ctx, "useradd", "--system", "--gid", serviceName, "--home-dir", stateDir, "--no-create-home", "--shell", "/sbin/nologin", serviceName)
		} else {
			e = runQuiet(ctx, "adduser", "-S", "-D", "-H", "-h", stateDir, "-s", "/sbin/nologin", "-G", serviceName, serviceName)
		}
		if e != nil {
			return 0, 0, e
		}
		u, e = user.Lookup(serviceName)
		if e != nil {
			return 0, 0, conflict("user " + serviceName)
		}
	}
	uid, e := strconv.ParseUint(u.Uid, 10, 32)
	if e != nil || uid == 0 || u.Gid != g.Gid || u.HomeDir != stateDir {
		return 0, 0, conflict("user " + serviceName)
	}
	// A resumed account must retain the disabled login shell and empty group list.
	passwd, e := os.ReadFile("/etc/passwd")
	if e != nil {
		return 0, 0, conflict("/etc/passwd")
	}
	valid := false
	for line := range strings.SplitSeq(string(passwd), "\n") {
		f := strings.Split(line, ":")
		if len(f) == 7 && f[0] == serviceName {
			valid = f[6] == "/sbin/nologin"
		}
	}
	if !valid {
		return 0, 0, conflict("user " + serviceName + " shell")
	}
	return uint32(uid), uint32(gid), nil
}
func service(ctx context.Context, init, action string) error {
	if init == "systemd" {
		if action == "enable" {
			return runQuiet(ctx, "systemctl", "enable", serviceName+".service")
		}
		return runQuiet(ctx, "systemctl", action, serviceName+".service")
	}
	if action == "enable" {
		return runQuiet(ctx, "rc-update", "add", serviceName, "default")
	}
	return runQuiet(ctx, "rc-service", serviceName, action)
}
func running(ctx context.Context, init string) bool {
	if init == "systemd" {
		return runQuiet(ctx, "systemctl", "is-active", "--quiet", serviceName+".service") == nil
	}
	return service(ctx, init, "status") == nil
}
func child(ctx context.Context, uid, gid uint32, args []string, input []byte) ([]byte, []byte, error) {
	c := exec.CommandContext(ctx, binDir+"/meshstrata-agent", args...)
	c.Env = []string{"PATH=/usr/sbin:/usr/bin:/sbin:/bin", "LANG=C", "HOME=" + stateDir}
	c.SysProcAttr = &syscall.SysProcAttr{Credential: &syscall.Credential{Uid: uid, Gid: gid, NoSetGroups: false}, Pdeathsig: syscall.SIGTERM, AmbientCaps: []uintptr{unix.CAP_NET_BIND_SERVICE}}
	c.Stdin = bytes.NewReader(input)
	var out, errout bytes.Buffer
	c.Stdout = &out
	c.Stderr = &errout
	e := c.Run()
	return out.Bytes(), errout.Bytes(), e
}
func receiptFor(p control.SetupPlan) *control.SetupReceipt {
	b, e := plain(stateDir+"/setup/outbox.json", 256<<10)
	if e != nil {
		return nil
	}
	var box struct {
		Plan    control.SetupPlan     `json:"plan"`
		Report  control.SetupReport   `json:"report"`
		Receipt *control.SetupReceipt `json:"receipt"`
	}
	if control.DecodeSetupJSON(b, &box) != nil || !reflect.DeepEqual(box.Plan, p) || !box.Report.Matches(p) || box.Receipt == nil || box.Receipt.State != "accepted" || box.Receipt.Contract != control.SetupContract || box.Receipt.Plan != p.Plan || box.Receipt.Report != box.Report.Report {
		return nil
	}
	return box.Receipt
}
func readInput(f *os.File) ([]byte, error) {
	st, e := f.Stat()
	if e != nil {
		return nil, ErrPolicy
	}
	if st.Mode().IsRegular() {
		s := st.Sys().(*syscall.Stat_t)
		allowed := s.Uid == uint32(os.Geteuid())
		if v, e := strconv.ParseUint(os.Getenv("SUDO_UID"), 10, 32); e == nil {
			allowed = allowed || s.Uid == uint32(v)
		}
		path, e := os.Readlink("/proc/self/fd/" + strconv.Itoa(int(f.Fd())))
		if e != nil {
			return nil, ErrPolicy
		}
		parent, e := os.Lstat(filepath.Dir(path))
		if e != nil || !parent.IsDir() || parent.Mode().Perm() != 0700 || parent.Sys().(*syscall.Stat_t).Uid != s.Uid || st.Mode().Perm() != 0600 || s.Nlink != 1 || !allowed {
			return nil, ErrPolicy
		}
	} else {
		path, e := os.Readlink("/proc/self/fd/" + strconv.Itoa(int(f.Fd())))
		if e != nil || !strings.HasPrefix(path, "pipe:[") {
			return nil, ErrPolicy
		}
	}
	b, e := io.ReadAll(io.LimitReader(f, (256<<10)+1))
	if e != nil || len(b) > 256<<10 {
		clear(b)
		return nil, ErrPolicy
	}
	return b, nil
}
func Install(ctx context.Context, o Options, input *os.File, w io.Writer) (Result, error) {
	result := Result{Service: serviceName}
	p, e := Verify(o.Bundle, o.TrustKey, o.TrustSHA)
	if e != nil {
		return result, e
	}
	if o.InstallerSHA != "" && Hash(p.Files["meshstrata-installer"]) != o.InstallerSHA {
		return result, ErrPackage
	}
	result.PackageVerified = true
	result.BuildCommit = p.Manifest.BuildCommit
	if o.VerifyOnly {
		return result, nil
	}
	if os.Geteuid() != 0 || !o.InputStdin {
		return result, errors.New("INSTALL_ROOT_AND_RESTRICTED_STDIN_REQUIRED")
	}
	init, e := platform()
	if e != nil {
		return result, e
	}
	raw, e := readInput(input)
	if e != nil {
		return result, e
	}
	defer clear(raw)
	var in setupInput
	if control.DecodeSetupJSON(raw, &in) != nil || in.Contract != control.SetupContract || !in.Plan.Valid() || len(in.EnrollmentToken) != 0 && len(in.EnrollmentToken) != 43 {
		return result, ErrPolicy
	}
	if init == "openrc" && in.Plan.Choices.PoolFirst < 1024 {
		return result, errors.New("SETUP_UNSUPPORTED")
	}
	cfg, ca, e := protectedConfig(ctx, o, in.Plan)
	if e != nil {
		return result, e
	}
	cfgRaw := encoded(cfg)
	mark := encoded(intent{Contract: "meshstrata.node-install.v1", Package: p.Digest, Config: Hash(cfgRaw), CA: Hash(ca), Init: init})
	unitPath := "/etc/systemd/system/meshstrata-node.service"
	unit := p.Files["meshstrata-node.service"]
	mode := os.FileMode(0644)
	if init == "openrc" {
		unitPath = "/etc/init.d/meshstrata-node"
		unit = p.Files["meshstrata-node.openrc"]
		mode = 0755
	}
	// Check every initial collision before claiming any resource. A durable intent
	// is atomically installed before creating accounts, payloads, config or state.
	if _, e = os.Lstat(configDir); errors.Is(e, os.ErrNotExist) {
		if accountExists() {
			return result, conflict("account or group " + serviceName)
		}
		if running(ctx, init) {
			return result, conflict("running service " + serviceName)
		}
		for _, path := range []string{stateDir, binDir, unitPath, "/usr/lib/systemd/system/meshstrata-node.service", "/lib/systemd/system/meshstrata-node.service", "/etc/runlevels/default/meshstrata-node", "/run/meshstrata-node.pid", "/run/supervise-daemon/meshstrata-node", "/run/systemd/system/meshstrata-node.service", "/run/systemd/transient/meshstrata-node.service", "/etc/conf.d/meshstrata-node", "/etc/systemd/system/meshstrata-node.service.d", "/run/systemd/system/meshstrata-node.service.d", "/usr/lib/systemd/system/meshstrata-node.service.d"} {
			if _, e := os.Lstat(path); !errors.Is(e, os.ErrNotExist) {
				return result, conflict(path)
			}
		}
	}
	if e = approve(o, cfg, w); e != nil {
		return result, e
	}
	if e = ownedDir(configDir, 0755, 0, 0, mark); e != nil {
		return result, e
	}
	lock, e := os.OpenFile(configDir+"/install.lock", os.O_CREATE|os.O_RDWR|syscall.O_NOFOLLOW, 0600)
	if e != nil {
		return result, conflict(configDir + "/install.lock")
	}
	defer lock.Close()
	if st, e := lock.Stat(); e != nil || !st.Mode().IsRegular() || st.Mode().Perm() != 0600 || st.Sys().(*syscall.Stat_t).Uid != 0 || st.Sys().(*syscall.Stat_t).Nlink != 1 {
		return result, conflict(configDir + "/install.lock")
	}
	if e = unix.Flock(int(lock.Fd()), unix.LOCK_EX|unix.LOCK_NB); e != nil {
		return result, errors.New("INSTALL_BUSY")
	}
	if _, e = os.Lstat(purgeRecordPath); !errors.Is(e, os.ErrNotExist) {
		return result, errors.New("INSTALL_UNINSTALL_PURGE_PENDING")
	}
	currentMark, e := plain(configDir+installMarker, 4096)
	if e != nil || !bytes.Equal(currentMark, mark) {
		return result, conflict(configDir + installMarker)
	}
	if e = syncDir(configDir); e != nil {
		return result, e
	}
	uid, gid, e := account(ctx, init)
	if e != nil {
		return result, e
	}
	if e = ownedDir(binDir, 0755, 0, 0, mark); e != nil {
		return result, e
	}
	if e = ownedDir(stateDir, 0700, int(uid), int(gid), mark); e != nil {
		return result, e
	}
	for _, name := range []string{"meshstrata-agent", "meshstrata-controller", "mihomo"} {
		if e = createFile(binDir+"/"+name, p.Files[name], 0755, 0, 0); e != nil {
			return result, e
		}
	}
	if e = ownedDir(configDir+"/trust", 0700, int(uid), int(gid), mark); e != nil {
		return result, e
	}
	if e = createFile(configDir+"/trust/controller-ca.pem", ca, 0600, int(uid), int(gid)); e != nil {
		return result, e
	}
	if e = createFile(configPath, cfgRaw, 0644, 0, 0); e != nil {
		return result, e
	}
	if e = createFile(configDir+"/manifest.json", p.Files["manifest.json"], 0644, 0, 0); e != nil {
		return result, e
	}
	if e = createFile(maintenancePath, p.Files["meshstrata-installer"], 0755, 0, 0); e != nil {
		return result, e
	}
	if e = createFile(unitPath, unit, mode, 0, 0); e != nil {
		return result, e
	}
	if init == "systemd" {
		if e = runQuiet(ctx, "systemctl", "daemon-reload"); e != nil {
			return result, e
		}
	}
	if e = validateService(ctx, init, unitPath); e != nil {
		return result, e
	}
	result.Installed = true
	// A running ordinary service owns the lifecycle lock. Exact accepted replay
	// needs no setup invocation or service restart, even after plan expiry.
	receipt := receiptFor(in.Plan)
	if receipt == nil {
		if running(ctx, init) {
			if e = service(ctx, init, "stop"); e != nil {
				return result, e
			}
		}
		_, stderr, setupErr := child(ctx, uid, gid, []string{"setup", "-config", configPath, "-input-stdin"}, raw)
		in.EnrollmentToken = ""
		clear(raw)
		receipt = receiptFor(in.Plan)
		if setupErr != nil {
			// An outbox already persisted by A can resume through ordinary run. Before
			// that stage, preserve initialization and ask for the same approved input.
			if _, e := plain(stateDir+"/setup/outbox.json", 256<<10); e == nil {
				_ = service(ctx, init, "enable")
				_ = service(ctx, init, "start")
			}
			for _, code := range []string{"SETUP_PLAN_STALE", "LOCAL_POLICY_DENIED", "SETUP_LOCAL_MISMATCH", "SETUP_UNSUPPORTED"} {
				if bytes.Contains(stderr, []byte(code)) {
					return result, errors.New(code)
				}
			}
			return result, errors.New("SETUP_UNAVAILABLE")
		}
		if receipt == nil {
			return result, errors.New("SETUP_UNAVAILABLE")
		}
	}
	if e = service(ctx, init, "enable"); e != nil {
		return result, e
	}
	if e = service(ctx, init, "start"); e != nil {
		return result, e
	}
	// Init's active status alone can race an immediate crash. Require the ordinary
	// Agent health socket, check as its own UID, and active status together.
	deadline := time.Now().Add(15 * time.Second)
	for time.Now().Before(deadline) {
		probeCtx, cancel := context.WithTimeout(ctx, 2*time.Second)
		_, _, healthErr := child(probeCtx, uid, gid, []string{"healthcheck", "-config", configPath}, nil)
		cancel()
		if healthErr == nil && running(ctx, init) {
			result.ServiceRunning = true
			result.SetupReported = true
			result.Receipt = receipt
			return result, nil
		}
		select {
		case <-ctx.Done():
			return result, ErrService
		case <-time.After(200 * time.Millisecond):
		}
	}
	return result, ErrService
}

// Refuse platform overrides: the reviewed template must be the loaded service,
// including on resumed installation, not merely a matching file on disk.
func validateService(ctx context.Context, init, unitPath string) error {
	if init == "openrc" {
		if _, e := os.Lstat("/etc/conf.d/meshstrata-node"); !errors.Is(e, os.ErrNotExist) {
			return conflict("/etc/conf.d/meshstrata-node")
		}
		return nil
	}
	for _, property := range []string{"FragmentPath", "DropInPaths"} {
		cmd := exec.CommandContext(ctx, "systemctl", "show", "--property="+property, "--value", serviceName+".service")
		cmd.Env = []string{"PATH=/usr/sbin:/usr/bin:/sbin:/bin", "LANG=C"}
		out, e := cmd.Output()
		if e != nil {
			return ErrService
		}
		value := strings.TrimSpace(string(out))
		if property == "FragmentPath" && value != unitPath || property == "DropInPaths" && value != "" {
			return conflict("systemd " + property + "=" + value)
		}
	}
	return nil
}
