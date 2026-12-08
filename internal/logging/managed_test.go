package logging

import (
	"context"
	"encoding/json"
	"errors"
	"log/slog"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"syscall"
	"testing"
	"time"
)

func managedFixture(t *testing.T) (*Writer, *Manager, string) {
	t.Helper()
	dir := t.TempDir()
	os.Chmod(dir, 0700)
	w, e := Open(dir, "agent", DefaultPolicy())
	if e != nil {
		t.Fatal(e)
	}
	m, e := NewManager(w, "warn")
	if e != nil {
		t.Fatal(e)
	}
	t.Cleanup(func() { w.Close() })
	return w, m, dir
}
func managedCommand(rev int64) ManagedPolicy {
	return ManagedPolicy{Authority: strings.Repeat("a", 26), Revision: rev, Policy: Spec("info", Policy{FileBytes: 256, Files: 2, TotalBytes: 512, Retention: time.Hour})}
}
func TestManagedPolicyLimitsFilteringCASAndPersistFailure(t *testing.T) {
	w, m, dir := managedFixture(t)
	log := m.Logger()
	if log.Enabled(context.Background(), slog.LevelInfo) {
		t.Fatal("startup overridden")
	}
	c := managedCommand(2)
	report, e := m.Apply(c)
	if e != nil || report.Revision != 2 || report.Source != "management" || report.EffectiveLevel != "info" {
		t.Fatal(report, e)
	}
	for i := 0; i < 20; i++ {
		log.Warn("private secret message", "password", "TOPSECRET", "code", "TEST")
	}
	files, e := filepath.Glob(filepath.Join(dir, "logs", "agent.*.log"))
	if e != nil || len(files) > 2 || len(files) == 0 {
		t.Fatal(files, e)
	}
	var size int64
	for _, p := range files {
		data, e := os.ReadFile(p)
		if e != nil || len(data) > 256 || strings.Contains(string(data), "TOPSECRET") || strings.Contains(string(data), "private secret") {
			t.Fatal(p, e)
		}
		size += int64(len(data))
	}
	if size > 512 {
		t.Fatal(size)
	}
	old := c
	old.Revision = 1
	if _, e = m.Apply(old); e != ErrPolicyConflict {
		t.Fatal("stale", e)
	}
	changed := c
	changed.Policy.Level = "error"
	if _, e = m.Apply(changed); e != ErrPolicyConflict {
		t.Fatal("revision reused", e)
	}
	w.Close()
	w, e = Open(dir, "agent", DefaultPolicy())
	if e != nil {
		t.Fatal(e)
	}
	defer w.Close()
	m, e = NewManager(w, "error")
	if e != nil || m.Report().Policy != c.Policy {
		t.Fatal("startup replaced persisted policy", e)
	}
	// Unknown hardlinks/symlinks are never replaced, and failed persistence must
	// not confirm or change the accepted revision.
	tmp := filepath.Join(dir, "logs", policyFile+".tmp")
	if e = os.Symlink("/does-not-exist", tmp); e != nil {
		t.Fatal(e)
	}
	next := c
	next.Revision++
	if _, e = m.Apply(next); e == nil {
		t.Fatal("unsafe temp accepted")
	}
	if m.Report().Revision != c.Revision {
		t.Fatal("failed write confirmed")
	}
}
func TestManagedDebugAbsoluteBootDeadlineRestartAndReplay(t *testing.T) {
	w, m, dir := managedFixture(t)
	now := time.Now().UTC()
	up := int64(100 * time.Second)
	m.now = func() time.Time { return now }
	m.uptime = func() int64 { return up }
	c := managedCommand(3)
	until := now.Add(2 * time.Second)
	c.DebugUntil = &until
	if r, e := m.Apply(c); e != nil || r.DebugState != "active" || !m.Logger().Enabled(context.Background(), slog.LevelDebug) {
		t.Fatal(r, e)
	}
	deadline := m.record.DeadlineBoot
	w.Close()
	w, e := Open(dir, "agent", DefaultPolicy())
	if e != nil {
		t.Fatal(e)
	}
	defer w.Close()
	m, e = NewManager(w, "warn")
	if e != nil {
		t.Fatal(e)
	}
	now = now.Add(time.Second)
	up += int64(time.Second)
	m.now = func() time.Time { return now }
	m.uptime = func() int64 { return up }
	if r := m.Report(); r.DebugState != "active" || m.record.DeadlineBoot != deadline {
		t.Fatal("restart renewed/forgot lease", r)
	}
	now = now.Add(-time.Hour)
	up += int64(2 * time.Second)
	if m.Level() == slog.LevelDebug {
		t.Fatal("backwards wall clock extended debug")
	}
	r, e := m.Apply(c)
	if e != nil || r.DebugState != "expired" || r.EffectiveLevel != "info" || m.record.DeadlineBoot != deadline {
		t.Fatal("replay reenabled debug", r, e)
	}
	fresh := managedCommand(4)
	later := now.Add(time.Minute)
	fresh.DebugUntil = &later
	if _, e = m.Apply(fresh); e != nil {
		t.Fatal(e)
	}
	m.boot = "different-boot"
	if r := m.Report(); r.DebugState != "restart_ended" || r.EffectiveLevel != "info" {
		t.Fatal("uncertain boot resumed debug", r)
	}
}
func TestManagedRealDeadlineWithoutControlOrPage(t *testing.T) {
	_, m, _ := managedFixture(t)
	c := managedCommand(2)
	until := time.Now().Add(150 * time.Millisecond)
	c.DebugUntil = &until
	if _, e := m.Apply(c); e != nil {
		t.Fatal(e)
	}
	ctx, cancel := context.WithCancel(context.Background())
	done := make(chan struct{})
	go func() { m.Run(ctx); close(done) }()
	defer func() { cancel(); <-done }()
	time.Sleep(250 * time.Millisecond)
	if m.Logger().Enabled(context.Background(), slog.LevelDebug) || m.Report().DebugState != "expired" {
		t.Fatal("no local expiry")
	}
}
func TestManagedLegacyLevelSpelling(t *testing.T) {
	w, _, _ := managedFixture(t)
	for _, level := range []string{"WARN", "DEBUG", "info+1"} {
		if _, e := NewManager(w, level); e != nil {
			t.Fatal(level, e)
		}
	}
}

// UTC may run ahead of the boot clock and then be corrected. Every path that
// first observes expiry must durably consume the lease before a same-boot restart.
func TestManagedEarlyUTCExpiryPersistsAcrossRollbackRestart(t *testing.T) {
	for _, consumer := range []string{"level", "report"} {
		for _, flush := range []string{"run", "refresh", "none"} {
			t.Run(consumer+"_"+flush, func(t *testing.T) {
				w, m, dir := managedFixture(t)
				base := time.Now().UTC()
				now := base
				up := int64(100 * time.Second)
				m.now = func() time.Time { return now }
				m.uptime = func() int64 { return up }
				command := managedCommand(3)
				until := base.Add(10 * time.Second)
				command.DebugUntil = &until
				if _, e := m.Apply(command); e != nil {
					t.Fatal(e)
				}
				now = until.Add(time.Millisecond)
				if consumer == "level" {
					if m.Level() == slog.LevelDebug {
						t.Fatal("early UTC expiry not observed")
					}
				} else {
					m.mu.Lock()
					r := m.report()
					m.mu.Unlock()
					if r.DebugState != "expired" {
						t.Fatal(r)
					}
				}
				now = base.Add(-time.Hour)
				switch flush {
				case "run":
					ctx, cancel := context.WithTimeout(context.Background(), 250*time.Millisecond)
					m.Run(ctx)
					cancel()
				case "refresh":
					_ = m.Report()
				}
				w.Close()
				nextWriter, e := Open(dir, "agent", DefaultPolicy())
				if e != nil {
					t.Fatal(e)
				}
				defer nextWriter.Close()
				next, e := NewManager(nextWriter, "warn")
				if e != nil {
					t.Fatal(e)
				}
				next.now = func() time.Time { return now }
				next.uptime = func() int64 { return up }
				if r := next.Report(); r.DebugState != "expired" || r.EffectiveLevel != "info" {
					t.Fatalf("debug revived after UTC rollback and same-boot restart (%s/%s): %+v", consumer, flush, r)
				}
			})
		}
	}
}

func TestManagedConsumedPersistenceRetry(t *testing.T) {
	_, m, dir := managedFixture(t)
	base := time.Now().UTC()
	now := base
	m.now = func() time.Time { return now }
	m.uptime = func() int64 { return int64(100 * time.Second) }
	command := managedCommand(3)
	until := base.Add(time.Second)
	command.DebugUntil = &until
	if _, e := m.Apply(command); e != nil {
		t.Fatal(e)
	}
	tmp := filepath.Join(dir, "logs", policyFile+".tmp")
	if e := os.Symlink("/does-not-exist", tmp); e != nil {
		t.Fatal(e)
	}
	now = until.Add(time.Millisecond)
	if m.Level() == slog.LevelDebug {
		t.Fatal("failed persistence kept debug enabled")
	}
	r := m.Report()
	if r.Logging.State != "degraded" || r.Logging.Code != "LOG_POLICY_PERSIST_FAILED" {
		t.Fatal("consumption write failure hidden", r)
	}
	if e := os.Remove(tmp); e != nil {
		t.Fatal(e)
	}
	deadline := time.Now().Add(2 * time.Second)
	for {
		r = m.Report()
		if r.Logging.State == "ready" {
			break
		}
		if time.Now().After(deadline) {
			t.Fatal("consumption persistence not retried", r)
		}
		time.Sleep(20 * time.Millisecond)
	}
	raw, e := os.ReadFile(filepath.Join(dir, "logs", policyFile))
	if e != nil {
		t.Fatal(e)
	}
	var record policyRecord
	if json.Unmarshal(raw, &record) != nil || !record.Consumed {
		t.Fatal("consumed lease not durable after retry")
	}
}

func TestManagedFIFORejectHelper(t *testing.T) {
	dir := os.Getenv("MESHSTRATA_POLICY_FIFO_HELPER")
	if dir == "" {
		t.Skip("subprocess helper")
	}
	w, e := Open(dir, "agent", DefaultPolicy())
	if e != nil {
		t.Fatal(e)
	}
	defer w.Close()
	if _, e = NewManager(w, "warn"); !errors.Is(e, ErrUnsafe) {
		t.Fatalf("FIFO not rejected: %v", e)
	}
}
func TestManagedFIFORefusedWithoutBlocking(t *testing.T) {
	dir := t.TempDir()
	if e := os.Chmod(dir, 0700); e != nil {
		t.Fatal(e)
	}
	logs := filepath.Join(dir, "logs")
	if e := os.Mkdir(logs, 0700); e != nil {
		t.Fatal(e)
	}
	if e := syscall.Mkfifo(filepath.Join(logs, policyFile), 0600); e != nil {
		t.Fatal(e)
	}
	ctx, cancel := context.WithTimeout(context.Background(), 2*time.Second)
	defer cancel()
	cmd := exec.CommandContext(ctx, os.Args[0], "-test.run=^TestManagedFIFORejectHelper$", "-test.v")
	cmd.Env = append(os.Environ(), "MESHSTRATA_POLICY_FIFO_HELPER="+dir)
	out, e := cmd.CombinedOutput()
	if ctx.Err() != nil {
		t.Fatal("policy FIFO load blocked")
	}
	if e != nil {
		t.Fatalf("FIFO helper: %v %s", e, out)
	}
}

func TestManagedBackgroundRetriesConsumedAfterEarlierRead(t *testing.T) {
	_, m, dir := managedFixture(t)
	base := time.Now().UTC()
	now := base
	m.now = func() time.Time { return now }
	m.uptime = func() int64 { return int64(100 * time.Second) }
	command := managedCommand(3)
	until := base.Add(time.Second)
	command.DebugUntil = &until
	if _, e := m.Apply(command); e != nil {
		t.Fatal(e)
	}
	tmp := filepath.Join(dir, "logs", policyFile+".tmp")
	if e := os.Symlink("/does-not-exist", tmp); e != nil {
		t.Fatal(e)
	}
	now = until.Add(time.Millisecond)
	_ = m.Level() // first save fails after consuming
	now = base.Add(-time.Hour)
	if e := os.Remove(tmp); e != nil {
		t.Fatal(e)
	}
	ctx, cancel := context.WithCancel(context.Background())
	done := make(chan struct{})
	go func() { m.Run(ctx); close(done) }()
	defer func() { cancel(); <-done }()
	deadline := time.Now().Add(2 * time.Second)
	for {
		raw, e := os.ReadFile(filepath.Join(dir, "logs", policyFile))
		var stored policyRecord
		if e == nil && json.Unmarshal(raw, &stored) == nil && stored.Consumed {
			break
		}
		if time.Now().After(deadline) {
			t.Fatal("background skipped already-consumed dirty lease")
		}
		time.Sleep(20 * time.Millisecond)
	}
}
