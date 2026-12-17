package node

import (
	"bytes"
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"io/fs"
	"os"
	"os/exec"
	"path/filepath"
	"strconv"
	"strings"
	"syscall"

	"golang.org/x/sys/unix"
)

const (
	installMarker   = "/.meshstrata-installer"
	stateMarker     = "user.meshstrata.node-install"
	installLock     = configDir + "/install.lock"
	purgeRecordPath = configDir + "/.meshstrata-uninstall"
)

var errUninstallConflict = errors.New("UNINSTALL_UNSAFE_OR_UNMANAGED")

type UninstallOptions struct {
	Confirm, Purge                           bool
	Bundle, TrustKey, TrustSHA, InstallerSHA string
}

type uninstallHost struct {
	root string
	run  func(context.Context, string, ...string) ([]byte, error)
	idle func(uint32, []string) error
}

type uninstallPlan struct {
	init, unit, enabled     string
	programs, config        []string
	binMarker, state, trust bool
	uid, gid                uint32
	hasUser, hasGroup       bool
	record                  purgeRecord
	purgeInProgress         bool
}

// Keep root-owned proof of the service account through an interrupted purge,
// after the account-owned trust and state directories have been removed.
type purgeRecord struct {
	Install string `json:"install"`
	UID     uint32 `json:"uid"`
	GID     uint32 `json:"gid"`
}

func Uninstall(ctx context.Context, o UninstallOptions, output io.Writer) error {
	if os.Geteuid() != 0 {
		return errors.New("UNINSTALL_ROOT_REQUIRED")
	}
	if o.Bundle != "" || o.TrustKey != "" || o.TrustSHA != "" || o.InstallerSHA != "" {
		p, err := Verify(o.Bundle, o.TrustKey, o.TrustSHA)
		if err != nil || o.InstallerSHA != "" && Hash(p.Files["meshstrata-installer"]) != o.InstallerSHA {
			return ErrPackage
		}
	}
	init, err := platform()
	if err != nil {
		return err
	}
	host := uninstallHost{root: "/", run: uninstallCommand, idle: uninstallProcesses}
	return host.uninstall(ctx, init, o, output)
}

func uninstallCommand(ctx context.Context, name string, args ...string) ([]byte, error) {
	cmd := exec.CommandContext(ctx, name, args...)
	cmd.Env = []string{"PATH=/usr/sbin:/usr/bin:/sbin:/bin", "LANG=C"}
	out, err := cmd.Output()
	if err != nil {
		return nil, fmt.Errorf("UNINSTALL_SERVICE_OR_ACCOUNT_COMMAND_FAILED (%s %s): %w", name, strings.Join(args, " "), err)
	}
	return out, nil
}

func uninstallProcesses(uid uint32, programs []string) error {
	// An independently started process may still be using the package or account.
	// Refuse to remove it; do not signal processes outside the checked service.
	installed := make([]fs.FileInfo, 0, len(programs))
	for _, path := range programs {
		info, err := os.Stat(path)
		if err != nil {
			return err
		}
		installed = append(installed, info)
	}
	processes, err := os.ReadDir("/proc")
	if err != nil {
		return err
	}
	for _, entry := range processes {
		if _, err := strconv.Atoi(entry.Name()); err != nil {
			continue
		}
		path := "/proc/" + entry.Name()
		if uid != 0 {
			status, err := os.ReadFile(path + "/status")
			if err != nil && !errors.Is(err, fs.ErrNotExist) {
				return err
			}
			for line := range strings.SplitSeq(string(status), "\n") {
				if ids, ok := strings.CutPrefix(line, "Uid:"); ok {
					for _, id := range strings.Fields(ids) {
						if id == strconv.FormatUint(uint64(uid), 10) {
							return errors.New("UNINSTALL_NODE_ACCOUNT_STILL_IN_USE")
						}
					}
				}
			}
		}
		if exe, err := os.Stat(path + "/exe"); err == nil {
			for _, info := range installed {
				if os.SameFile(exe, info) {
					return errors.New("UNINSTALL_NODE_PROGRAM_STILL_IN_USE")
				}
			}
		}
	}
	return nil
}

func (h uninstallHost) path(path string) string { return filepath.Join(h.root, path) }

func (h uninstallHost) unsafe(path string) error {
	return fmt.Errorf("%w (%s)", errUninstallConflict, path)
}

// check verifies every existing parent and the final inode without following
// symlinks. A nil inode means a fixed-path resource is absent.
func (h uninstallHost) check(path string, mode fs.FileMode, uid, gid uint32) (fs.FileInfo, error) {
	full := h.path(path)
	for parent := filepath.Dir(full); ; parent = filepath.Dir(parent) {
		st, err := os.Lstat(parent)
		if errors.Is(err, fs.ErrNotExist) {
			continue
		}
		if err != nil || !st.IsDir() || st.Mode()&0022 != 0 {
			return nil, h.unsafe(path)
		}
		owner := st.Sys().(*syscall.Stat_t).Uid
		if owner != 0 && owner != uid {
			return nil, h.unsafe(path)
		}
		if parent == h.root {
			break
		}
	}
	st, err := os.Lstat(full)
	if errors.Is(err, fs.ErrNotExist) {
		return nil, nil
	}
	if err != nil || st.Mode() != mode {
		return nil, h.unsafe(path)
	}
	stat := st.Sys().(*syscall.Stat_t)
	if stat.Uid != uid || stat.Gid != gid || !st.IsDir() && stat.Nlink != 1 || !sameMount(filepath.Dir(full), full) {
		return nil, h.unsafe(path)
	}
	return st, nil
}

func sameMount(parent, path string) bool {
	var outer, inner unix.Statx_t
	const flags = unix.AT_SYMLINK_NOFOLLOW | unix.AT_NO_AUTOMOUNT
	return unix.Statx(unix.AT_FDCWD, parent, flags, unix.STATX_MNT_ID, &outer) == nil &&
		unix.Statx(unix.AT_FDCWD, path, flags, unix.STATX_MNT_ID, &inner) == nil &&
		outer.Mask&unix.STATX_MNT_ID != 0 && inner.Mask&unix.STATX_MNT_ID != 0 && outer.Mnt_id == inner.Mnt_id
}

func (h uninstallHost) fixedFile(path string, mode fs.FileMode, uid, gid uint32, digest string) (bool, error) {
	st, err := h.check(path, mode, uid, gid)
	if st == nil || err != nil {
		return false, err
	}
	f, err := os.OpenFile(h.path(path), os.O_RDONLY|syscall.O_NOFOLLOW|syscall.O_NONBLOCK, 0)
	if err != nil {
		return false, h.unsafe(path)
	}
	defer f.Close()
	info, err := f.Stat()
	if err != nil || !os.SameFile(st, info) || info.Size() > 192<<20 {
		return false, h.unsafe(path)
	}
	sum := sha256.New()
	if _, err := io.Copy(sum, f); err != nil || hex.EncodeToString(sum.Sum(nil)) != digest {
		return false, h.unsafe(path)
	}
	return true, nil
}

func (h uninstallHost) manifest(mark intent) (Manifest, error) {
	path := configDir + "/manifest.json"
	var m Manifest
	st, err := h.check(path, 0644, 0, 0)
	if err != nil || st == nil {
		return m, h.unsafe(path)
	}
	raw, err := plain(h.path(path), 64<<10)
	if err != nil || decodeManifest(raw, &m) != nil || m.Contract != "meshstrata.node-package.v1" || len(m.Files) != len(PackageFiles)-1 {
		return m, h.unsafe(path)
	}
	// Bind the installed manifest (including the digest of each payload) to the
	// root-owned install marker using the original signed checksum inventory.
	var sums strings.Builder
	for _, name := range PackageFiles {
		hash := m.Files[name]
		if name == "manifest.json" {
			hash = Hash(raw)
		}
		if !isDigest(hash) {
			return m, h.unsafe(path)
		}
		fmt.Fprintf(&sums, "%s  %s\n", hash, name)
	}
	if Hash([]byte(sums.String())) != mark.Package {
		return m, h.unsafe(path)
	}
	return m, nil
}

func isDigest(raw string) bool {
	_, err := hex.DecodeString(raw)
	return len(raw) == 64 && err == nil && raw == strings.ToLower(raw)
}

func (h uninstallHost) membership() (uid, gid uint32, hasUser, hasGroup bool, err error) {
	passwd, err := plain(h.path("/etc/passwd"), 4<<20)
	if err != nil {
		return 0, 0, false, false, err
	}
	group, err := plain(h.path("/etc/group"), 4<<20)
	if err != nil {
		return 0, 0, false, false, err
	}
	id := func(value string) uint32 {
		n, _ := strconv.ParseUint(value, 10, 32)
		return uint32(n)
	}
	for line := range strings.SplitSeq(string(group), "\n") {
		f := strings.Split(line, ":")
		if f[0] == serviceName {
			if hasGroup || len(f) != 4 || id(f[2]) == 0 || (f[3] != "" && f[3] != serviceName) {
				return 0, 0, false, false, h.unsafe("/etc/group")
			}
			hasGroup, gid = true, id(f[2])
		}
		if len(f) == 4 && f[0] != serviceName && strings.Contains(","+f[3]+",", ","+serviceName+",") {
			return 0, 0, false, false, h.unsafe("/etc/group")
		}
	}
	for line := range strings.SplitSeq(string(passwd), "\n") {
		f := strings.Split(line, ":")
		if f[0] != serviceName {
			continue
		}
		if hasUser || !hasGroup || len(f) != 7 || id(f[2]) == 0 || id(f[3]) != gid || f[5] != stateDir || f[6] != "/sbin/nologin" {
			return 0, 0, false, false, h.unsafe("/etc/passwd")
		}
		hasUser, uid = true, id(f[2])
	}
	for line := range strings.SplitSeq(string(passwd), "\n") {
		f := strings.Split(line, ":")
		if len(f) == 7 && f[0] != serviceName && (hasUser && id(f[2]) == uid || hasGroup && id(f[3]) == gid) {
			return 0, 0, false, false, h.unsafe("/etc/passwd")
		}
	}
	for line := range strings.SplitSeq(string(group), "\n") {
		f := strings.Split(line, ":")
		if len(f) == 4 && f[0] != serviceName && hasGroup && id(f[2]) == gid {
			return 0, 0, false, false, h.unsafe("/etc/group")
		}
	}
	return uid, gid, hasUser, hasGroup, nil
}

func (h uninstallHost) stateTree(uid, gid uint32) error {
	root := h.path(stateDir)
	return filepath.WalkDir(root, func(path string, d fs.DirEntry, err error) error {
		if err != nil {
			return err
		}
		if path == root {
			return nil
		}
		rel, _ := filepath.Rel(root, path)
		if filepath.Dir(rel) == "." {
			switch rel {
			case "runtime", "logs", "identity", "setup":
				if !d.IsDir() {
					return h.unsafe(stateDir + "/" + rel)
				}
			case "runtime-mode", "process.lock", "stage1-control.json":
				if !d.Type().IsRegular() {
					return h.unsafe(stateDir + "/" + rel)
				}
			case "health.sock":
				if d.Type() != fs.ModeSocket {
					return h.unsafe(stateDir + "/" + rel)
				}
			default:
				return h.unsafe(stateDir + "/" + rel)
			}
		}
		st, err := d.Info()
		if err != nil {
			return err
		}
		stat := st.Sys().(*syscall.Stat_t)
		mode := st.Mode()
		if (mode.Type() != fs.ModeSocket && mode&0077 != 0) || stat.Uid != uid || stat.Gid != gid ||
			!(mode.IsRegular() || mode.IsDir() || mode.Type() == fs.ModeSocket) ||
			!mode.IsDir() && stat.Nlink != 1 || !sameMount(filepath.Dir(path), path) {
			return h.unsafe(stateDir + "/" + rel)
		}
		return nil
	})
}

func (h uninstallHost) validateUnit(ctx context.Context, p uninstallPlan) error {
	for _, path := range []string{"/etc/conf.d/meshstrata-node", "/etc/init.d/meshstrata-node"} {
		if path == p.unit {
			continue
		}
		if _, err := os.Lstat(h.path(path)); !errors.Is(err, fs.ErrNotExist) {
			return h.unsafe(path)
		}
	}
	if p.init == "openrc" {
		runlevels, err := os.ReadDir(h.path("/etc/runlevels"))
		if err != nil {
			return err
		}
		for _, level := range runlevels {
			if level.Name() == "default" {
				continue
			}
			for _, path := range []string{
				"/etc/runlevels/" + level.Name() + "/" + serviceName,
				"/etc/conf.d/" + serviceName + "." + level.Name(),
			} {
				if _, err := os.Lstat(h.path(path)); !errors.Is(err, fs.ErrNotExist) {
					return h.unsafe(path)
				}
			}
		}
		if _, err := os.Lstat(h.path("/etc/conf.d/" + serviceName + ".default")); !errors.Is(err, fs.ErrNotExist) {
			return h.unsafe("/etc/conf.d/" + serviceName + ".default")
		}
		return nil
	}
	const name = serviceName + ".service"
	for _, parent := range []string{"/etc/systemd/system", "/run/systemd/system", "/run/systemd/transient", "/usr/lib/systemd/system", "/lib/systemd/system"} {
		for _, path := range []string{parent + "/" + name, parent + "/" + name + ".d"} {
			if path == p.unit {
				continue
			}
			if _, err := os.Lstat(h.path(path)); !errors.Is(err, fs.ErrNotExist) {
				return h.unsafe(path)
			}
		}
	}
	if p.unit == "" {
		return nil
	}
	args := []string{"show", name}
	for _, property := range []string{"Names", "FragmentPath", "DropInPaths", "ConsistsOf", "BoundBy", "RequiredBy", "PropagatesStopTo", "TriggeredBy", "UpheldBy"} {
		args = append(args, "--property="+property)
	}
	out, err := h.run(ctx, "systemctl", args...)
	if err != nil {
		return err
	}
	values := make(map[string]string)
	for line := range strings.SplitSeq(string(out), "\n") {
		if k, v, ok := strings.Cut(line, "="); ok {
			values[k] = v
		}
	}
	if values["Names"] != name || values["FragmentPath"] != p.unit {
		return h.unsafe(p.unit)
	}
	for _, property := range []string{"DropInPaths", "ConsistsOf", "BoundBy", "RequiredBy", "PropagatesStopTo", "TriggeredBy", "UpheldBy"} {
		if values[property] != "" {
			return fmt.Errorf("%w (systemd %s)", errUninstallConflict, property)
		}
	}
	return nil
}

func (h uninstallHost) plan(ctx context.Context, init string, purge bool) (uninstallPlan, error) {
	p := uninstallPlan{init: init}
	marker := configDir + installMarker
	st, err := h.check(marker, 0600, 0, 0)
	if err != nil || st == nil {
		return p, h.unsafe(marker)
	}
	raw, err := plain(h.path(marker), 4096)
	var mark intent
	if err != nil || json.Unmarshal(raw, &mark) != nil || !bytes.Equal(raw, encoded(mark)) ||
		mark.Contract != "meshstrata.node-install.v1" || mark.Init != init ||
		!isDigest(mark.Package) || !isDigest(mark.Config) || !isDigest(mark.CA) {
		return p, h.unsafe(marker)
	}
	m, err := h.manifest(mark)
	if err != nil {
		return p, err
	}
	p.uid, p.gid, p.hasUser, p.hasGroup, err = h.membership()
	if err != nil {
		return p, err
	}
	p.record = purgeRecord{Install: Hash(raw), UID: p.uid, GID: p.gid}
	if st, err = h.check(purgeRecordPath, 0600, 0, 0); err != nil {
		return p, err
	} else if st != nil {
		var pending purgeRecord
		data, err := plain(h.path(purgeRecordPath), 4096)
		if err != nil || json.Unmarshal(data, &pending) != nil || !bytes.Equal(data, encoded(pending)) ||
			pending.Install != p.record.Install || p.hasUser && pending.UID != p.uid || p.hasGroup && pending.GID != p.gid {
			return p, h.unsafe(purgeRecordPath)
		}
		if !purge {
			return p, errors.New("UNINSTALL_PURGE_PENDING_RUN_WITH_PURGE")
		}
		p.record, p.purgeInProgress = pending, true
	}

	configPresent, err := h.fixedFile(configPath, 0644, 0, 0, mark.Config)
	if err != nil {
		return p, err
	}
	if configPresent {
		p.config = append(p.config, configPath)
	}
	if ok, err := h.fixedFile(maintenancePath, 0755, 0, 0, m.Files["meshstrata-installer"]); err != nil {
		return p, err
	} else if ok {
		p.config = append(p.config, maintenancePath)
	}

	trust := configDir + "/trust"
	var trustMarker, caPresent bool
	if st, err = h.check(trust, fs.ModeDir|0700, p.uid, p.gid); err != nil {
		return p, err
	} else if st != nil {
		if !p.hasUser {
			return p, h.unsafe(trust)
		}
		p.trust = true
		entries, err := os.ReadDir(h.path(trust))
		if err != nil {
			return p, err
		}
		for _, ent := range entries {
			switch ent.Name() {
			case ".meshstrata-installer":
				trustMarker, err = h.fixedFile(trust+installMarker, 0600, p.uid, p.gid, Hash(raw))
			case "controller-ca.pem":
				caPresent, err = h.fixedFile(trust+"/controller-ca.pem", 0600, p.uid, p.gid, mark.CA)
			default:
				return p, h.unsafe(trust + "/" + ent.Name())
			}
			if err != nil {
				return p, err
			}
		}
	}
	if st, err = h.check(stateDir, fs.ModeDir|0700, p.uid, p.gid); err != nil {
		return p, err
	} else if st != nil {
		var attr [4096]byte
		n, err := unix.Lgetxattr(h.path(stateDir), stateMarker, attr[:])
		if !p.hasUser || err != nil || !bytes.Equal(raw, attr[:n]) {
			return p, h.unsafe(stateDir)
		}
		p.state = true
		if purge {
			if err = h.stateTree(p.uid, p.gid); err != nil {
				return p, err
			}
		}
	}
	if st, err = h.check(binDir, fs.ModeDir|0755, 0, 0); err != nil {
		return p, err
	} else if st != nil {
		p.binMarker, err = h.fixedFile(binDir+installMarker, 0600, 0, 0, Hash(raw))
		if err != nil {
			return p, err
		}
		for _, name := range []string{"meshstrata-agent", "meshstrata-controller", "mihomo"} {
			path := binDir + "/" + name
			ok, err := h.fixedFile(path, 0755, 0, 0, m.Files[name])
			if err != nil || ok && !p.binMarker {
				return p, h.unsafe(path)
			}
			if ok {
				p.programs = append(p.programs, path)
			}
		}
	}
	if purge && !p.purgeInProgress && p.hasGroup && (!p.hasUser || !p.state && !trustMarker) {
		return p, h.unsafe("/etc/passwd")
	}

	unit, enabled, name, mode := "/etc/systemd/system/meshstrata-node.service",
		"/etc/systemd/system/multi-user.target.wants/meshstrata-node.service", "meshstrata-node.service", fs.FileMode(0644)
	if init == "openrc" {
		unit, enabled, name, mode = "/etc/init.d/meshstrata-node", "/etc/runlevels/default/meshstrata-node", "meshstrata-node.openrc", 0755
	}
	if ok, err := h.fixedFile(unit, mode, 0, 0, m.Files[name]); err != nil {
		return p, err
	} else if ok {
		if !p.hasUser || !p.state || !trustMarker || !caPresent || !configPresent || len(p.programs) != 3 {
			return p, h.unsafe(unit)
		}
		p.unit = unit
	}
	if st, err = h.check(enabled, fs.ModeSymlink|0777, 0, 0); err != nil {
		return p, err
	} else if st != nil {
		target, err := os.Readlink(h.path(enabled))
		if err != nil {
			return p, err
		}
		if !filepath.IsAbs(target) {
			target = filepath.Clean(filepath.Join(filepath.Dir(enabled), target))
		}
		if target != unit || p.unit == "" {
			return p, h.unsafe(enabled)
		}
		p.enabled = enabled
	}
	if err = h.validateUnit(ctx, p); err != nil {
		return p, err
	}
	return p, nil
}

func (h uninstallHost) remove(path string) error {
	if err := os.Remove(h.path(path)); err != nil && !errors.Is(err, fs.ErrNotExist) {
		return err
	}
	return nil
}

func (h uninstallHost) uninstall(ctx context.Context, init string, o UninstallOptions, output io.Writer) error {
	st, err := h.check(configDir, fs.ModeDir|0755, 0, 0)
	if err != nil || st == nil {
		return h.unsafe(configDir)
	}
	st, err = h.check(installLock, 0600, 0, 0)
	if err != nil || st == nil {
		return h.unsafe(installLock)
	}
	lock, err := os.OpenFile(h.path(installLock), os.O_RDONLY|syscall.O_NOFOLLOW|syscall.O_NONBLOCK, 0)
	if err != nil {
		return err
	}
	defer lock.Close()
	if info, err := lock.Stat(); err != nil || !os.SameFile(info, st) {
		return h.unsafe(installLock)
	}
	if err := unix.Flock(int(lock.Fd()), unix.LOCK_EX|unix.LOCK_NB); err != nil {
		return errors.New("INSTALL_BUSY")
	}
	p, err := h.plan(ctx, init, o.Purge)
	if err != nil {
		return err
	}

	status := "Preview"
	if o.Confirm {
		status = "Confirmed"
	}
	fmt.Fprintf(output, "%s: local %s (%s) uninstall\n", status, serviceName, init)
	if p.unit != "" {
		fmt.Fprintf(output, "  Stop service and remove %s\n", p.unit)
	}
	if p.enabled != "" {
		fmt.Fprintf(output, "  Disable startup via %s\n", p.enabled)
	}
	for _, path := range p.programs {
		fmt.Fprintf(output, "  Remove %s\n", path)
	}
	if o.Purge {
		fmt.Fprintf(output, "  Permanently remove dedicated configuration, identity, private keys and state in %s and %s, and the %s service account and group.\n", configDir, stateDir, serviceName)
	} else {
		fmt.Fprintf(output, "  Keep configuration, maintenance command, and private state in %s and %s.\n", configDir, stateDir)
	}
	if !o.Confirm {
		fmt.Fprintln(output, "Preview complete. Add --confirm to apply.")
		return nil
	}

	if p.unit != "" {
		if init == "systemd" {
			_, err = h.run(ctx, "systemctl", "--job-mode=ignore-dependencies", "stop", serviceName+".service")
		} else {
			_, err = h.run(ctx, "rc-service", "--nodeps", serviceName, "stop")
		}
		if err != nil {
			return err
		}
	}
	if err = h.idle(p.uid, p.programs); err != nil {
		return err
	}
	if p.enabled != "" {
		if err = h.remove(p.enabled); err != nil {
			return err
		}
	}
	if p.unit != "" {
		if err = h.remove(p.unit); err != nil {
			return err
		}
	}
	if init == "systemd" {
		if _, err = h.run(ctx, "systemctl", "daemon-reload"); err != nil {
			return err
		}
	} else {
		for _, runtimePath := range []string{"/run/meshstrata-node.pid", "/run/supervise-daemon/meshstrata-node"} {
			if st, err := os.Lstat(h.path(runtimePath)); err == nil && (st.Mode().IsRegular() || st.Mode().Type() == fs.ModeSocket) {
				if err = h.remove(runtimePath); err != nil {
					return err
				}
			}
		}
	}
	for _, path := range p.programs {
		if err = h.remove(path); err != nil {
			return err
		}
	}
	if p.binMarker {
		if err = h.remove(binDir + installMarker); err != nil {
			return err
		}
		if err = h.remove(binDir); err != nil {
			if errors.Is(err, syscall.ENOTEMPTY) {
				fmt.Fprintf(output, "Warning: kept non-empty directory %s containing unmanaged files; remove them before reinstalling.\n", binDir)
			} else {
				return err
			}
		}
	}
	if o.Purge {
		if err = h.purge(ctx, p, output); err != nil {
			return err
		}
	}
	fmt.Fprintln(output, "Local node uninstall complete.")
	return nil
}

func (h uninstallHost) purge(ctx context.Context, p uninstallPlan, output io.Writer) error {
	if !p.purgeInProgress {
		if err := writeNewFile(h.path(purgeRecordPath), encoded(p.record), 0600, 0, 0); err != nil {
			return err
		}
	}
	if p.state {
		// The service is stopped and the account has no running processes. Check
		// the private tree again now that neither the Agent nor Mihomo can write it.
		if err := h.stateTree(p.uid, p.gid); err != nil {
			return err
		}
		root, err := os.OpenRoot(h.path(filepath.Dir(stateDir)))
		if err != nil {
			return err
		}
		defer root.Close()
		if err = root.RemoveAll(filepath.Base(stateDir)); err != nil {
			return err
		}
	}
	if p.trust {
		trust := configDir + "/trust"
		for _, path := range []string{trust + "/controller-ca.pem", trust + installMarker, trust} {
			if err := h.remove(path); err != nil {
				return err
			}
		}
	}
	if p.hasUser {
		cmd := "userdel"
		if p.init == "openrc" {
			cmd = "deluser"
		}
		if _, err := h.run(ctx, cmd, serviceName); err != nil {
			return err
		}
	}
	_, _, hasUser, hasGroup, err := h.membership()
	if err != nil {
		return err
	}
	if hasUser {
		return h.unsafe("/etc/passwd")
	}
	if hasGroup {
		cmd := "groupdel"
		if p.init == "openrc" {
			cmd = "delgroup"
		}
		if _, err = h.run(ctx, cmd, serviceName); err != nil {
			return err
		}
	}
	for _, path := range append(p.config, configDir+"/manifest.json", purgeRecordPath, configDir+installMarker, installLock, configDir) {
		if err = h.remove(path); err != nil {
			if path == configDir && errors.Is(err, syscall.ENOTEMPTY) {
				fmt.Fprintf(output, "Warning: kept non-empty directory %s containing unmanaged files; remove them before reinstalling.\n", configDir)
			} else {
				return err
			}
		}
	}
	return nil
}
