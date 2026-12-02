package runtime

import (
	"context"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/nicccce/meshstrata/agent/internal/mihomo"
	core "github.com/nicccce/meshstrata/internal/mihomo"
)

// This tests only the existing managed kernel logging path, without opening any
// protocol/OS matrix or another application's instance.
func TestManagedKernelLogSink(t *testing.T) {
	binary := os.Getenv("B16_MIHOMO_BINARY")
	if binary == "" {
		t.Skip("explicit locked kernel required")
	}
	dir, err := os.MkdirTemp("", "b16-k-")
	if err != nil {
		t.Fatal(err)
	}
	defer os.RemoveAll(dir)
	socket := filepath.Join(dir, "m.sock")
	cfg, expected, err := core.Generate(nil, core.DNS{Enable: true, EnhancedMode: "normal", Nameserver: []string{"127.0.0.1"}, DefaultNameserver: []string{"127.0.0.1"}}, socket, []string{"MATCH,REJECT"})
	if err != nil {
		t.Fatal(err)
	}
	cfg.Secret = strings.Repeat("f", 32)
	raw, err := json.Marshal(cfg)
	if err != nil {
		t.Fatal(err)
	}
	path := filepath.Join(dir, configName(core.Digest(raw)))
	if err = os.WriteFile(path, raw, 0600); err != nil {
		t.Fatal(err)
	}
	adapter, err := mihomo.New(mihomo.Options{Binary: binary, BinarySHA256: core.LinuxAMD64SHA256, WorkDir: dir, StateDir: dir, ConfigDir: dir, SocketPath: socket, Secret: cfg.Secret})
	if err != nil {
		t.Fatal(err)
	}
	ctx, cancel := context.WithTimeout(context.Background(), 15*time.Second)
	defer cancel()
	executable, args, err := adapter.Startup(ctx, mihomo.Candidate{Path: path, Digest: core.Digest(raw), Expected: expected})
	if err != nil {
		t.Fatal(err)
	}
	options := ProcessOptions{Binary: binary, WorkDir: dir, ConfigDir: dir, StateDir: dir}
	process, err := NewProcess(options)
	if err != nil {
		t.Fatal(err)
	}
	defer func() {
		ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
		defer cancel()
		if err := process.Stop(ctx); err != nil {
			t.Error(err)
		}
	}()
	pid, err := process.Start(ctx, executable, args)
	if err != nil {
		t.Fatal(err)
	}
	for {
		if info, err := os.Lstat(socket); err == nil && info.Mode()&os.ModeSocket != 0 {
			break
		}
		if ctx.Err() != nil {
			t.Fatal("kernel API did not appear")
		}
		time.Sleep(20 * time.Millisecond)
	}
	for _, fd := range []int{1, 2} {
		target, err := os.Readlink(fmt.Sprintf("/proc/%d/fd/%d", pid, fd))
		if err != nil || target != "/dev/null" {
			t.Fatal("kernel output not discarded", fd, target, err)
		}
	}
	adopted, err := NewProcess(options)
	if err != nil {
		t.Fatal(err)
	}
	status, err := adopted.Status(ctx)
	if err != nil || status.PID != pid || !status.Running {
		t.Fatal("kernel not adopted", status, err)
	}
	for _, fd := range []int{1, 2} {
		target, err := os.Readlink(fmt.Sprintf("/proc/%d/fd/%d", pid, fd))
		if err != nil || target != "/dev/null" {
			t.Fatal("output changed on adoption", target, err)
		}
	}
	files, _ := filepath.Glob(filepath.Join(dir, "*.log"))
	if len(files) != 0 {
		t.Fatal("kernel created file logs", files)
	}
	if cfg.LogLevel != "silent" {
		t.Fatal("kernel log level changed")
	}
	t.Log("locked Mihomo actual managed startup and adoption: silent, fd1/fd2=/dev/null, no file logs")
}
