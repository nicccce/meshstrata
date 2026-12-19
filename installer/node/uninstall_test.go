package node

import (
	"bytes"
	"context"
	"errors"
	"fmt"
	"io"
	"io/fs"
	"net"
	"os"
	"path/filepath"
	"reflect"
	"strings"
	"testing"

	"golang.org/x/sys/unix"
)

type uninstallFixture struct {
	host          uninstallHost
	calls         []string
	unit, enabled string
}

func newUninstallFixture(t *testing.T, init string) *uninstallFixture {
	t.Helper()
	if os.Geteuid() != 0 {
		t.Skip("fixture uses installer-owned root files and a distinct service UID")
	}
	f := &uninstallFixture{host: uninstallHost{root: t.TempDir()}}
	f.unit, f.enabled = "/etc/systemd/system/meshstrata-node.service", "/etc/systemd/system/multi-user.target.wants/meshstrata-node.service"
	unitName, mode := "meshstrata-node.service", fs.FileMode(0644)
	if init == "openrc" {
		f.unit, f.enabled, unitName, mode = "/etc/init.d/meshstrata-node", "/etc/runlevels/default/meshstrata-node", "meshstrata-node.openrc", 0755
	}
	f.host.run = func(_ context.Context, name string, args ...string) ([]byte, error) {
		if name == "systemctl" && args[0] == "show" {
			return []byte("Names=meshstrata-node.service\nFragmentPath=" + f.unit + "\n"), nil
		}
		f.calls = append(f.calls, strings.Join(append([]string{name}, args...), " "))
		if name == "userdel" || name == "deluser" {
			f.write(t, "/etc/passwd", "root:x:0:0:root:/root:/bin/sh\n", 0644, false)
		}
		if name == "groupdel" || name == "delgroup" {
			f.write(t, "/etc/group", "root:x:0:\n", 0644, false)
		}
		return nil, nil
	}
	f.host.idle = func(uint32, []string) error { return nil }
	f.write(t, "/etc/passwd", "root:x:0:0:root:/root:/bin/sh\nmeshstrata-node:x:65533:65534::/var/lib/meshstrata-node:/sbin/nologin\n", 0644, false)
	f.write(t, "/etc/group", "root:x:0:\nmeshstrata-node:x:65534:\n", 0644, false)

	m := Manifest{
		Contract: "meshstrata.node-package.v1", OS: "linux", Architecture: "amd64",
		BaseCommit: strings.Repeat("0", 40), BuildCommit: strings.Repeat("0", 40) + "+working-tree." + strings.Repeat("1", 16),
		SourceDigest: strings.Repeat("1", 64), GoVersion: "fixture", Version: "v0.1.0-rc.99",
		BuildTime: "2000-01-01T01:00:00Z", Trust: "fixture", Files: make(map[string]string),
	}
	for _, name := range PackageFiles {
		if name != "manifest.json" {
			m.Files[name] = Hash([]byte(name))
		}
	}
	mRaw := encoded(m)
	var sums strings.Builder
	for _, name := range PackageFiles {
		digest := m.Files[name]
		if name == "manifest.json" {
			digest = Hash(mRaw)
		}
		fmt.Fprintf(&sums, "%s  %s\n", digest, name)
	}
	mark := string(encoded(intent{
		Contract: "meshstrata.node-install.v1", Package: Hash([]byte(sums.String())),
		Config: Hash([]byte("fixture config")), CA: Hash([]byte("fixture CA")), Init: init,
	}))
	f.write(t, configPath, "fixture config", 0644, false)
	f.write(t, installLock, "", 0600, false)
	f.write(t, configDir+installMarker, mark, 0600, false)
	f.write(t, configDir+"/manifest.json", string(mRaw), 0644, false)
	f.write(t, maintenancePath, "meshstrata-installer", 0755, false)
	f.write(t, configDir+"/trust"+installMarker, mark, 0600, true)
	f.write(t, configDir+"/trust/controller-ca.pem", "fixture CA", 0600, true)
	f.write(t, stateDir+"/identity/management-identity.json", "private identity", 0600, true)
	f.write(t, stateDir+"/runtime/config/materials/private.json", "private key", 0600, true)
	if err := unix.Setxattr(f.host.path(stateDir), stateMarker, []byte(mark), 0); err != nil {
		t.Fatal(err)
	}
	f.write(t, binDir+installMarker, mark, 0600, false)
	for _, name := range []string{"meshstrata-agent", "meshstrata-controller", "mihomo"} {
		f.write(t, binDir+"/"+name, name, 0755, false)
	}
	f.write(t, f.unit, unitName, mode, false)
	if err := os.MkdirAll(filepath.Dir(f.host.path(f.enabled)), 0755); err != nil {
		t.Fatal(err)
	}
	target := f.unit
	if init == "systemd" {
		target = "../meshstrata-node.service"
	}
	if err := os.Symlink(target, f.host.path(f.enabled)); err != nil {
		t.Fatal(err)
	}
	f.write(t, "/etc/meshstrata-controller/controller.json", "separate controller", 0600, false)
	f.write(t, "/etc/systemd/system/meshstrata-controller.service", "separate systemd controller", 0644, false)
	f.write(t, "/etc/init.d/meshstrata-controller", "separate OpenRC controller", 0755, false)
	return f
}

func (f *uninstallFixture) write(t *testing.T, path, content string, mode fs.FileMode, private bool) {
	t.Helper()
	full := f.host.path(path)
	dir := filepath.Dir(full)
	if err := os.MkdirAll(dir, 0755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(full, []byte(content), mode); err != nil {
		t.Fatal(err)
	}
	if !private {
		return
	}
	for _, name := range []string{stateDir, configDir + "/trust"} {
		anchor := f.host.path(name)
		if !strings.HasPrefix(full, anchor+"/") {
			continue
		}
		for {
			if err := os.Chown(dir, 65533, 65534); err != nil {
				t.Fatal(err)
			}
			if err := os.Chmod(dir, 0700); err != nil {
				t.Fatal(err)
			}
			if dir == anchor {
				break
			}
			dir = filepath.Dir(dir)
		}
	}
	if err := os.Chown(full, 65533, 65534); err != nil {
		t.Fatal(err)
	}
}

func (f *uninstallFixture) status(t *testing.T, present bool, paths ...string) {
	t.Helper()
	for _, path := range paths {
		_, err := os.Lstat(f.host.path(path))
		if present && err != nil || !present && !errors.Is(err, fs.ErrNotExist) {
			t.Fatalf("presence of %s should be %v, stat returned %v", path, present, err)
		}
	}
}

func TestUninstallPreviewRemoveAndPurge(t *testing.T) {
	for _, init := range []string{"systemd", "openrc"} {
		t.Run(init, func(t *testing.T) {
			f := newUninstallFixture(t, init)
			ctx := context.Background()
			var out bytes.Buffer
			f.write(t, binDir+"/admin-notes", "unmanaged", 0600, false)
			f.write(t, configDir+"/admin-notes", "unmanaged", 0600, false)

			if err := f.host.uninstall(ctx, init, UninstallOptions{Purge: true}, &out); err != nil {
				t.Fatal(err)
			}
			f.status(t, true, f.unit, f.enabled, configPath, maintenancePath, stateDir)
			if len(f.calls) != 0 || !strings.Contains(out.String(), "--confirm") || strings.Contains(out.String(), "fixture CA") {
				t.Fatalf("unsafe preview %q, calls %v", out.String(), f.calls)
			}

			if err := f.host.uninstall(ctx, init, UninstallOptions{Confirm: true}, io.Discard); err != nil {
				t.Fatal(err)
			}
			f.status(t, false, f.unit, f.enabled, binDir+"/meshstrata-agent", binDir+"/mihomo", binDir+"/meshstrata-controller")
			f.status(t, true, configPath, maintenancePath, stateDir, configDir+"/trust/controller-ca.pem")
			expected := []string{"systemctl --job-mode=ignore-dependencies stop meshstrata-node.service", "systemctl daemon-reload"}
			if init == "openrc" {
				expected = []string{"rc-service --nodeps meshstrata-node stop"}
			}
			if !reflect.DeepEqual(f.calls, expected) {
				t.Fatalf("service commands %v, want %v", f.calls, expected)
			}
			if err := f.host.uninstall(ctx, init, UninstallOptions{Confirm: true, Purge: true}, io.Discard); err != nil {
				t.Fatal(err)
			}
			f.status(t, false, configPath, maintenancePath, stateDir, configDir+"/trust")
			f.status(t, true, configDir+"/admin-notes", binDir+"/admin-notes", "/etc/meshstrata-controller/controller.json", "/etc/systemd/system/meshstrata-controller.service", "/etc/init.d/meshstrata-controller")
			if _, _, user, group, err := f.host.membership(); err != nil || user || group {
				t.Fatalf("account or group survived purge: %v %v %v", user, group, err)
			}
		})
	}
}

func TestUninstallRejectsUnsafeResourcesBeforeStopping(t *testing.T) {
	for _, tc := range []struct {
		name   string
		tamper func(*testing.T, *uninstallFixture)
	}{
		{"foreign unit", func(t *testing.T, f *uninstallFixture) { f.write(t, f.unit, "foreign unit", 0644, false) }},
		{"manifest tampering", func(t *testing.T, f *uninstallFixture) {
			f.write(t, configDir+"/manifest.json", "fake manifest", 0644, false)
		}},
		{"group used by Controller", func(t *testing.T, f *uninstallFixture) {
			f.write(t, "/etc/group", "root:x:0:\nmeshstrata-node:x:65534:meshstrata-controller\n", 0644, false)
		}},
		{"state hardlink", func(t *testing.T, f *uninstallFixture) {
			if err := os.Link(f.host.path(stateDir+"/identity/management-identity.json"), f.host.path("/outside")); err != nil {
				t.Fatal(err)
			}
		}},
		{"state symlink", func(t *testing.T, f *uninstallFixture) {
			if err := os.Symlink(f.host.path("/etc/meshstrata-controller"), f.host.path(stateDir+"/runtime/escape")); err != nil {
				t.Fatal(err)
			}
		}},
		{"foreign state content", func(t *testing.T, f *uninstallFixture) { f.write(t, stateDir+"/admin-data", "unmanaged", 0600, true) }},
		{"foreign enablement link", func(t *testing.T, f *uninstallFixture) {
			if err := os.Remove(f.host.path(f.enabled)); err != nil {
				t.Fatal(err)
			}
			if err := os.Symlink("/etc/systemd/system/meshstrata-controller.service", f.host.path(f.enabled)); err != nil {
				t.Fatal(err)
			}
		}},
	} {
		t.Run(tc.name, func(t *testing.T) {
			f := newUninstallFixture(t, "systemd")
			tc.tamper(t, f)
			if err := f.host.uninstall(context.Background(), "systemd", UninstallOptions{Confirm: true, Purge: true}, io.Discard); !errors.Is(err, errUninstallConflict) {
				t.Fatalf("expected safety refusal, got %v", err)
			}
			f.status(t, true, f.unit, f.enabled, configPath, maintenancePath, stateDir, binDir+"/meshstrata-agent")
			if len(f.calls) != 0 {
				t.Fatalf("changed service/account before refusal: %v", f.calls)
			}
		})
	}
}

func TestUninstallServiceFailurePreservesFiles(t *testing.T) {
	f := newUninstallFixture(t, "openrc")
	f.host.run = func(_ context.Context, name string, _ ...string) ([]byte, error) {
		return nil, fmt.Errorf("%s failed", name)
	}
	if err := f.host.uninstall(context.Background(), "openrc", UninstallOptions{Confirm: true, Purge: true}, io.Discard); err == nil {
		t.Fatal("expected stop failure")
	}
	f.status(t, true, f.unit, f.enabled, configPath, maintenancePath, stateDir, binDir+"/meshstrata-agent")
}

func TestUninstallPurgeCanRetryAccountFailure(t *testing.T) {
	f := newUninstallFixture(t, "openrc")
	run := f.host.run
	f.host.run = func(ctx context.Context, name string, args ...string) ([]byte, error) {
		if name == "deluser" {
			return nil, errors.New("temporary account update failure")
		}
		return run(ctx, name, args...)
	}
	ctx := context.Background()
	o := UninstallOptions{Confirm: true, Purge: true}
	if err := f.host.uninstall(ctx, "openrc", o, io.Discard); err == nil {
		t.Fatal("expected account update failure")
	}
	f.status(t, true, purgeRecordPath, configPath, maintenancePath)
	f.status(t, false, f.unit, f.enabled, stateDir, configDir+"/trust", binDir)
	f.host.run = run

	// A replacement account with the same name cannot inherit purge authorization.
	f.write(t, "/etc/passwd", "root:x:0:0:root:/root:/bin/sh\nmeshstrata-node:x:65532:65534::/var/lib/meshstrata-node:/sbin/nologin\n", 0644, false)
	if err := f.host.uninstall(ctx, "openrc", o, io.Discard); !errors.Is(err, errUninstallConflict) {
		t.Fatalf("expected refusal for replacement account, got %v", err)
	}
	f.write(t, "/etc/passwd", "root:x:0:0:root:/root:/bin/sh\nmeshstrata-node:x:65533:65534::/var/lib/meshstrata-node:/sbin/nologin\n", 0644, false)
	if err := f.host.uninstall(ctx, "openrc", o, io.Discard); err != nil {
		t.Fatal(err)
	}
	f.status(t, false, configDir)
}

// t.TempDir includes the test name in the Unix socket path (107 bytes max).
func TestUninstallOpenRCRuntimeAndGroup(t *testing.T) {
	f := newUninstallFixture(t, "openrc")
	f.write(t, "/etc/group", "root:x:0:\nmeshstrata-node:x:65534:meshstrata-node\n", 0644, false)
	f.write(t, "/run/meshstrata-node.pid", "1234\n", 0644, false)
	f.write(t, "/run/supervise-daemon/meshstrata-node", "stale", 0600, false)
	f.write(t, binDir+"/admin-notes", "unmanaged", 0600, false)
	f.write(t, configDir+"/admin-notes", "unmanaged", 0600, false)
	apiDir := f.host.path(stateDir + "/runtime/api")
	if err := os.MkdirAll(apiDir, 0700); err != nil {
		t.Fatal(err)
	}
	if err := os.Chown(apiDir, 65533, 65534); err != nil {
		t.Fatal(err)
	}
	sockPath := filepath.Join(apiDir, "m.sock")
	ln, err := net.Listen("unix", sockPath)
	if err != nil {
		t.Fatal(err)
	}
	defer ln.Close()
	if err := os.Chmod(sockPath, 0666); err != nil {
		t.Fatal(err)
	}
	if err := os.Chown(sockPath, 65533, 65534); err != nil {
		t.Fatal(err)
	}

	var out bytes.Buffer
	if err := f.host.uninstall(context.Background(), "openrc", UninstallOptions{Confirm: true, Purge: true}, &out); err != nil {
		t.Fatal(err)
	}
	f.status(t, false, "/run/meshstrata-node.pid", "/run/supervise-daemon/meshstrata-node")
	if !strings.Contains(out.String(), "kept non-empty directory "+binDir) || !strings.Contains(out.String(), "kept non-empty directory "+configDir) {
		t.Fatalf("expected non-empty directory warnings, got %q", out.String())
	}
}
