package main

import (
	"context"
	"errors"
	"golang.org/x/sys/unix"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func checkReject(t *testing.T, f func()) {
	t.Helper()
	if attempt(f) == nil {
		t.Fatal("unsafe input accepted")
	}
}
func TestUnsafeFileShapesAndGroup(t *testing.T) {
	p := filepath.Join(t.TempDir(), "file")
	if e := os.WriteFile(p, []byte("value"), 0600); e != nil {
		t.Fatal(e)
	}
	read(p, os.Getuid(), os.Getgid(), 0600, 100)
	checkReject(t, func() { read(p, os.Getuid(), os.Getgid()+1000, 0600, 100) })
	link := p + ".link"
	if e := os.Symlink(p, link); e != nil {
		t.Fatal(e)
	}
	checkReject(t, func() { plain(link) })
	os.Remove(link)
	if e := os.Link(p, link); e != nil {
		t.Fatal(e)
	}
	checkReject(t, func() { plain(p) })
	os.Remove(link)
	os.Chmod(p, 0666)
	checkReject(t, func() { plain(p) })
}
func TestJSONDuplicateNestedAndTrailing(t *testing.T) {
	for _, b := range []string{`{"package":"old","package":"new"}`, `{"outer":{"id":1,"id":2}}`, `{} {}`, `[1,]`} {
		if uniqueJSON([]byte(b)) {
			t.Fatal("invalid JSON accepted", b)
		}
	}
	if !uniqueJSON([]byte(`{"a":[{},1,true,null]}`)) {
		t.Fatal("valid JSON refused")
	}
}
func TestNativeLockExcludesOtherOpenDescription(t *testing.T) {
	p := filepath.Join(t.TempDir(), "lock")
	os.WriteFile(p, nil, 0600)
	release := locked(p, os.Getuid(), os.Getgid())
	e := attempt(func() { locked(p, os.Getuid(), os.Getgid()) })
	if !errors.Is(e, unix.EWOULDBLOCK) {
		t.Fatalf("concurrent actor not excluded: %v", e)
	}
	release()
	locked(p, os.Getuid(), os.Getgid())()
}
func TestAtomicCancellationPreservesOldAndWholePublication(t *testing.T) {
	p := filepath.Join(t.TempDir(), "payload")
	os.WriteFile(p, []byte("old"), 0600)
	ctx = context.Background()
	atomic(p, []byte("new"), os.Getuid(), os.Getgid(), 0755)
	if string(plain(p)) != "new" || info(p).Mode().Perm() != 0755 {
		t.Fatal("publication failed")
	}
	c, cancel := context.WithCancel(context.Background())
	ctx = c
	cancel()
	checkReject(t, func() { atomic(p, []byte("partial"), os.Getuid(), os.Getgid(), 0755) })
	if string(plain(p)) != "new" {
		t.Fatal("cancel overwrote current file")
	}
	ctx = context.Background()
	d, _ := os.ReadDir(filepath.Dir(p))
	if len(d) != 1 {
		t.Fatal("temporary file leaked")
	}
}
func TestInstallerIntentCanonicalOrderAndPackageBinding(t *testing.T) {
	old := intent{"meshstrata.node-install.v1", profiles["old"].Product, "config", "ca", "systemd"}
	raw := encode(old)
	var parsed intent
	decode(raw, &parsed)
	if !in(raw, encode(parsed)) {
		t.Fatal("native intent cannot round trip")
	}
	next := parsed
	next.Package = profiles["new"].Product
	if in(raw, encode(next)) {
		t.Fatal("package ownership ignored")
	}
	checkReject(t, func() { decode([]byte(`{"package":"old","package":"new"}`), &parsed) })
}

func TestRunDistinguishesQuietSuccessAndFailure(t *testing.T) {
	ctx = context.Background()
	if run([]string{"/bin/sh", "-c", "exit 0"}, -1, -1, false, time.Second) == nil {
		t.Fatal("quiet successful status treated as failure")
	}
	if run([]string{"/bin/sh", "-c", "exit 1"}, -1, -1, false, time.Second) != nil {
		t.Fatal("failed status accepted")
	}
}

func TestActualPrimaryGroupRecordsAndRejectedMemberships(t *testing.T) {
	for _, raw := range []string{"root:x:0:\nmeshstrata-node:x:997:\n", "root:x:0:\nmeshstrata-node:x:101:meshstrata-node\n"} {
		gid := "997"
		if strings.Contains(raw, ":101:") {
			gid = "101"
		}
		checkNodeGroups([]byte(raw), gid)
	}
	for _, raw := range []string{
		"meshstrata-node:x:101:other\n", "meshstrata-node:x:101:meshstrata-node,other\n",
		"meshstrata-node:x:101:meshstrata-node,meshstrata-node\n", "meshstrata-node:x:101:meshstrata-node,\n",
		"meshstrata-node:x:102:meshstrata-node\n", "meshstrata-node:x:101:\nextra:x:102:meshstrata-node\n",
		"meshstrata-node:x:101:\nextra:x:101:\n", "meshstrata-node:x:101:\nextra:x:0101:\n", "meshstrata-node:x:101:\nmeshstrata-node:x:101:\n",
		"root:x:0:\n",
	} {
		checkReject(t, func() { checkNodeGroups([]byte(raw), "101") })
	}
}

func TestActualOSReleaseLayoutsWithNarrowTrust(t *testing.T) {
	if os.Geteuid() != 0 {
		t.Skip("root-owned OS identity fixtures require root")
	}
	// A root-owned repository-local fixture permits the same trusted-ancestor
	// validation as production; no shared /etc path is changed.
	root, e := os.MkdirTemp(".", ".os-release-test-")
	if e != nil {
		t.Fatal(e)
	}
	defer os.RemoveAll(root)
	for _, n := range []string{"etc", "usr/lib"} {
		if e = os.MkdirAll(filepath.Join(root, n), 0755); e != nil {
			t.Fatal(e)
		}
	}
	target := filepath.Join(root, "usr/lib/os-release")
	p := filepath.Join(root, "etc/os-release")
	data := []byte("ID=ubuntu\n")
	os.WriteFile(target, data, 0644)
	for _, link := range []string{"../usr/lib/os-release", "/usr/lib/os-release"} {
		os.Symlink(link, p)
		if string(osReleaseAt(root)) != string(data) {
			t.Fatal("standard identity link rejected")
		}
		checkReject(t, func() { plain(p) })
		os.Remove(p)
	}
	os.WriteFile(p, []byte("ID=alpine\n"), 0644)
	if string(osReleaseAt(root)) != "ID=alpine\n" {
		t.Fatal("regular OS identity rejected")
	}
	os.Remove(p)
	for _, link := range []string{"../../outside", "../usr/lib/other", "/etc/passwd", "/usr/lib/../lib/os-release"} {
		os.Symlink(link, p)
		checkReject(t, func() { osReleaseAt(root) })
		os.Remove(p)
	}
	os.Symlink("../usr/lib/os-release", p)
	os.Chmod(target, 0666)
	checkReject(t, func() { osReleaseAt(root) })
	os.Chmod(target, 0644)
	if e := os.Chown(target, 1000, 0); e != nil {
		t.Fatal("ownership negative fixture needs permission:", e)
	}
	checkReject(t, func() { osReleaseAt(root) })
	if e := os.Chown(target, 0, 0); e != nil {
		t.Fatal(e)
	}
	if e := os.Lchown(p, 1000, 0); e != nil {
		t.Fatal("symlink ownership negative fixture needs permission:", e)
	}
	checkReject(t, func() { osReleaseAt(root) })
	if e := os.Lchown(p, 0, 0); e != nil {
		t.Fatal(e)
	}
	os.Link(target, target+".hardlink")
	checkReject(t, func() { osReleaseAt(root) })
	os.Remove(target + ".hardlink")
	os.Remove(target)
	os.Symlink("/etc/passwd", target)
	checkReject(t, func() { osReleaseAt(root) })
	os.Remove(target)
	os.WriteFile(target, data, 0644)
	os.Chmod(filepath.Join(root, "usr"), 0777)
	checkReject(t, func() { osReleaseAt(root) })
	os.Chmod(filepath.Join(root, "usr"), 0755)
}
