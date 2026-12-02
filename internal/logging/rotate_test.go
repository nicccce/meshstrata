package logging

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"os/exec"
	"os/signal"
	"path/filepath"
	"strings"
	"sync"
	"syscall"
	"testing"
	"time"
)

func privateState(t *testing.T) string { t.Helper(); return filepath.Join(t.TempDir(), "state") }
func checkedFiles(t *testing.T, w *Writer) ([]logFile, int64) {
	t.Helper()
	w.mu.Lock()
	defer w.mu.Unlock()
	files, err := w.list()
	if err != nil {
		t.Fatal(err)
	}
	var total int64
	if len(files) > w.policy.Files {
		t.Fatalf("retained %d files", len(files))
	}
	for _, file := range files {
		total += file.size
		if file.size > w.policy.FileBytes {
			t.Fatalf("file is %d bytes", file.size)
		}
		if !regular(file.info) {
			t.Fatal("unrestricted log file")
		}
	}
	if total > w.policy.TotalBytes {
		t.Fatalf("total is %d bytes", total)
	}
	return files, total
}
func TestDefaultBudgetActualFilesAndRestart(t *testing.T) {
	dir := privateState(t)
	p := DefaultPolicy()
	w, err := Open(dir, "agent", p)
	if err != nil {
		t.Fatal(err)
	}
	record := append(bytes.Repeat([]byte("b"), 8191), '\n')
	const records = 5120 // 40 MiB replayed through the actual file writer.
	for i := 0; i < records; i++ {
		if _, err := w.Write(record); err != nil {
			t.Fatal(err)
		}
	}
	files, total := checkedFiles(t, w)
	if len(files) != 4 || total != 20<<20 {
		t.Fatalf("files=%d total=%d", len(files), total)
	}
	names := make([]string, len(files))
	for i, file := range files {
		names[i] = file.name
	}
	w.Close()
	w, err = Open(dir, "agent", p)
	if err != nil {
		t.Fatal(err)
	}
	defer w.Close()
	if _, err = w.Write([]byte("restart\n")); err != nil {
		t.Fatal(err)
	}
	files, total = checkedFiles(t, w)
	if total >= 20<<20 || len(files) != 4 {
		t.Fatalf("restart count/total: %d/%d", len(files), total)
	}
	if files[len(files)-1].name == names[len(names)-1] {
		t.Fatal("full current file was extended past limit")
	}
	t.Logf("40 MiB replay: before restart 4 × %d bytes = %d; after restart %d files / %d bytes", p.FileBytes, 20<<20, len(files), total)
}
func TestSizeTotalAndConfigurationDecrease(t *testing.T) {
	p := Policy{FileBytes: 1000, Files: 4, TotalBytes: 1300, Retention: time.Hour}
	dir := privateState(t)
	w, err := Open(dir, "controller", p)
	if err != nil {
		t.Fatal(err)
	}
	for range 20 {
		if _, err = w.Write(bytes.Repeat([]byte("x"), 500)); err != nil {
			t.Fatal(err)
		}
		checkedFiles(t, w)
	}
	w.Close()
	p.Files = 1
	p.FileBytes = 300
	p.TotalBytes = 200
	w, err = Open(dir, "controller", p)
	if err != nil {
		t.Fatal(err)
	}
	defer w.Close()
	if _, err = w.Write(bytes.Repeat([]byte("y"), 200)); err != nil {
		t.Fatal(err)
	}
	files, total := checkedFiles(t, w)
	if len(files) != 1 || total != 200 {
		t.Fatal("decreased policy not enforced on restart")
	}
	if _, err = w.Write(bytes.Repeat([]byte("z"), 201)); !errors.Is(err, ErrRecordSize) {
		t.Fatal("oversize record accepted")
	}
	checkedFiles(t, w)
}
func TestRestartRetentionUsesCreationNameNotAppendMtime(t *testing.T) {
	now := time.Date(2026, 11, 30, 1, 0, 0, 0, time.UTC)
	clock := func() time.Time { return now }
	dir := privateState(t)
	p := DefaultPolicy()
	w, err := open(dir, "agent", p, clock)
	if err != nil {
		t.Fatal(err)
	}
	w.Write([]byte("old\n"))
	files, _ := checkedFiles(t, w)
	old := files[0].name
	w.Close()
	now = now.Add(p.Retention - time.Second)
	w, err = open(dir, "agent", p, clock)
	if err != nil {
		t.Fatal(err)
	}
	w.Write([]byte("recent append\n"))
	files, _ = checkedFiles(t, w)
	if len(files) != 1 || files[0].name != old {
		t.Fatal("ordinary restart unexpectedly rotated a non-full file")
	}
	w.Close()
	now = now.Add(time.Second)
	// Even a freshly touched append mtime must not prolong the oldest record.
	if err = os.Chtimes(filepath.Join(dir, "logs", old), now, now); err != nil {
		t.Fatal(err)
	}
	w, err = open(dir, "agent", p, clock)
	if err != nil {
		t.Fatal(err)
	}
	defer w.Close()
	files, total := checkedFiles(t, w)
	if len(files) != 0 || total != 0 {
		t.Fatal("expired content survived restart")
	}
	w.Write([]byte("new\n"))
	files, _ = checkedFiles(t, w)
	if files[0].name == old {
		t.Fatal("expired filename reused")
	}
}
func TestIdleRetentionAndClose(t *testing.T) {
	p := DefaultPolicy()
	p.Retention = time.Second
	w, err := Open(privateState(t), "controller", p)
	if err != nil {
		t.Fatal(err)
	}
	defer w.Close()
	w.Write([]byte("idle\n"))
	ctx, cancel := context.WithCancel(context.Background())
	done := make(chan struct{})
	go func() { defer close(done); w.Run(ctx) }()
	defer func() { cancel(); <-done }()
	deadline := time.Now().Add(3 * time.Second)
	for {
		files, _ := checkedFiles(t, w)
		if len(files) == 0 {
			break
		}
		if time.Now().After(deadline) {
			t.Fatal("idle expired log not removed")
		}
		time.Sleep(20 * time.Millisecond)
	}
}
func TestPartialWriteNoSpaceRecovery(t *testing.T) {
	w, err := Open(privateState(t), "agent", DefaultPolicy())
	if err != nil {
		t.Fatal(err)
	}
	defer w.Close()
	w.Write([]byte("retained\n"))
	_, before := checkedFiles(t, w)
	original := w.write
	w.write = func(f *os.File, p []byte) (int, error) { n, _ := f.Write(p[:3]); return n, syscall.ENOSPC }
	if _, err = w.Write([]byte("partial must not survive\n")); !errors.Is(err, syscall.ENOSPC) {
		t.Fatal(err)
	}
	_, after := checkedFiles(t, w)
	if after != before {
		t.Fatal("partial record retained")
	}
	if status := w.Status(); status.State != "degraded" || status.Code != "LOG_NO_SPACE" || status.Dropped != 1 {
		t.Fatal(status)
	}
	w.write = original
	if _, err = w.Write([]byte("recovered\n")); err != nil {
		t.Fatal(err)
	}
	if status := w.Status(); status.State != "ready" || status.Dropped != 1 {
		t.Fatal(status)
	}
}
func TestPrivateFilesAndForeignLogs(t *testing.T) {
	dir := privateState(t)
	w, err := Open(dir, "controller", DefaultPolicy())
	if err != nil {
		t.Fatal(err)
	}
	if _, err = Open(dir, "controller", DefaultPolicy()); !errors.Is(err, ErrInUse) {
		t.Fatal("second writer admitted", err)
	}
	foreign := filepath.Join(dir, "logs", "other-app.log")
	os.WriteFile(foreign, []byte("leave alone"), 0600)
	w.Write([]byte("own\n"))
	files, _ := checkedFiles(t, w)
	name := files[0].name
	w.Close()
	os.Remove(filepath.Join(dir, "logs", name))
	os.Symlink(foreign, filepath.Join(dir, "logs", name))
	if bad, err := Open(dir, "controller", DefaultPolicy()); !errors.Is(err, ErrUnsafe) {
		if bad != nil {
			bad.Close()
		}
		t.Fatal("followed matching log symlink", err)
	}
	raw, _ := os.ReadFile(foreign)
	if string(raw) != "leave alone" {
		t.Fatal("touched another application's file")
	}
}
func TestRealFileLimitChild(t *testing.T) {
	if os.Getenv("B16_FILE_LIMIT_CHILD") == "1" {
		var previous syscall.Rlimit
		if err := syscall.Getrlimit(syscall.RLIMIT_FSIZE, &previous); err != nil {
			t.Fatal(err)
		}
		reduced := previous
		reduced.Cur = 512
		signal.Ignore(syscall.SIGXFSZ)
		if err := syscall.Setrlimit(syscall.RLIMIT_FSIZE, &reduced); err != nil {
			t.Fatal(err)
		}
		defer syscall.Setrlimit(syscall.RLIMIT_FSIZE, &previous)
		dir := os.Getenv("B16_FILE_LIMIT_DIR")
		w, err := Open(dir, "agent", Policy{1024, 4, 4096, time.Hour})
		if err != nil {
			t.Fatal(err)
		}
		defer w.Close()
		if _, err = w.Write(bytes.Repeat([]byte("a"), 400)); err != nil {
			t.Fatal(err)
		}
		if _, err = w.Write(bytes.Repeat([]byte("b"), 400)); !errors.Is(err, syscall.EFBIG) {
			t.Fatal("expected real EFBIG", err)
		}
		_, total := checkedFiles(t, w)
		if total != 400 || w.Status().Code != "LOG_FILE_LIMIT" {
			t.Fatal(total, w.Status())
		}
		if err = syscall.Setrlimit(syscall.RLIMIT_FSIZE, &previous); err != nil {
			t.Fatal(err)
		}
		if _, err = w.Write(bytes.Repeat([]byte("c"), 400)); err != nil {
			t.Fatal(err)
		}
		_, total = checkedFiles(t, w)
		if total != 800 || w.Status().State != "ready" {
			t.Fatal(total, w.Status())
		}
		fmt.Println("actual RLIMIT_FSIZE: partial EFBIG rolled back to 400 bytes; recovered to 800 bytes")
		return
	}
	cmd := exec.Command(os.Args[0], "-test.run=^TestRealFileLimitChild$", "-test.v")
	cmd.Env = append(os.Environ(), "B16_FILE_LIMIT_CHILD=1", "B16_FILE_LIMIT_DIR="+privateState(t))
	out, err := cmd.CombinedOutput()
	if err != nil {
		t.Fatalf("child: %v\n%s", err, out)
	}
	if !strings.Contains(string(out), "actual RLIMIT_FSIZE") {
		t.Fatal(string(out))
	}
	t.Log(strings.TrimSpace(string(out)))
}

func TestIdleExpiryAfterQuietStartup(t *testing.T) {
	p := DefaultPolicy()
	p.Retention = time.Second
	w, err := Open(privateState(t), "agent", p)
	if err != nil {
		t.Fatal(err)
	}
	defer w.Close()
	// Signal from inside the maintenance mutex: the subsequent Write can only
	// proceed after Run has chosen its initial empty-directory wait duration.
	quiet := make(chan struct{})
	var once sync.Once
	w.now = func() time.Time { once.Do(func() { close(quiet) }); return time.Now() }
	ctx, cancel := context.WithCancel(context.Background())
	done := make(chan struct{})
	go func() { defer close(done); w.Run(ctx) }()
	defer func() { cancel(); <-done }()
	<-quiet
	if _, err = w.Write([]byte("arrived after quiet startup\n")); err != nil {
		t.Fatal(err)
	}
	deadline := time.Now().Add(3 * time.Second)
	for {
		files, _ := checkedFiles(t, w)
		if len(files) == 0 {
			return
		}
		if time.Now().After(deadline) {
			t.Fatal("new log did not wake the expiry scheduler")
		}
		time.Sleep(20 * time.Millisecond)
	}
}

func TestConcurrentRotation(t *testing.T) {
	p := Policy{4096, 4, 16384, time.Hour}
	w, err := Open(privateState(t), "agent", p)
	if err != nil {
		t.Fatal(err)
	}
	defer w.Close()
	logger := New(w, "warn")
	var workers sync.WaitGroup
	for i := range 8 {
		workers.Add(1)
		go func() {
			defer workers.Done()
			for n := range 200 {
				logger.Warn("Observation failed", "code", "OBSERVATION_UNAVAILABLE", "elapsed_ms", i*200+n)
			}
		}()
	}
	workers.Wait()
	files, _ := checkedFiles(t, w)
	for _, file := range files {
		raw, err := os.ReadFile(filepath.Join(w.dir, file.name))
		if err != nil {
			t.Fatal(err)
		}
		for _, line := range bytes.Split(bytes.TrimSpace(raw), []byte("\n")) {
			var v map[string]any
			if err = json.Unmarshal(line, &v); err != nil {
				t.Fatal("interleaved or partial concurrent record", err)
			}
		}
	}
	if status := w.Status(); status.State != "ready" || status.Dropped != 0 {
		t.Fatal(status)
	}
}

func TestClockRollbackDoesNotExtendOldFiles(t *testing.T) {
	now := time.Date(2026, 11, 30, 0, 0, 0, 0, time.UTC)
	clock := func() time.Time { return now }
	dir := privateState(t)
	w, err := open(dir, "agent", DefaultPolicy(), clock)
	if err != nil {
		t.Fatal(err)
	}
	w.Write([]byte("before clock rollback\n"))
	w.Close()
	now = now.Add(-24 * time.Hour)
	w, err = open(dir, "agent", DefaultPolicy(), clock)
	if err != nil {
		t.Fatal(err)
	}
	defer w.Close()
	files, _ := checkedFiles(t, w)
	if len(files) != 0 {
		t.Fatal("future creation stamp prolonged retention")
	}
	w.Write([]byte("after rollback\n"))
	files, _ = checkedFiles(t, w)
	if len(files) != 1 || !files[0].born.Equal(now) {
		t.Fatal(files)
	}
}
