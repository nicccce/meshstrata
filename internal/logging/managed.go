package logging

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"io"
	"log/slog"
	"os"
	"strconv"
	"strings"
	"sync"
	"syscall"
	"time"

	"golang.org/x/sys/unix"
)

const policyFile = ".managed-policy.json"

type policyRecord struct {
	Command      ManagedPolicy `json:"command"`
	BootID       string        `json:"boot_id"`
	DeadlineBoot int64         `json:"deadline_boot_ns"`
	Consumed     bool          `json:"consumed"`
	RestartEnded bool          `json:"restart_ended"`
}
type Manager struct {
	mu       sync.Mutex
	writer   *Writer
	baseline PolicySpec
	record   *policyRecord
	boot     string
	loaded   bool
	code     string
	dirty    bool      // record contains a transition not yet durably saved
	retryAt  time.Time // monotonic retry deadline, independent of UTC rollback
	now      func() time.Time
	uptime   func() int64
}

func bootTime() int64 {
	var t unix.Timespec
	if unix.ClockGettime(unix.CLOCK_BOOTTIME, &t) != nil {
		return -1
	}
	return t.Nano()
}
func NewManager(w *Writer, level string) (*Manager, error) {
	w.mu.Lock()
	var parsed slog.Level
	if parsed.UnmarshalText([]byte(level)) != nil {
		w.mu.Unlock()
		return nil, ErrUnsafe
	}
	baseline := Spec(strings.ToLower(parsed.String()), w.policy)
	w.mu.Unlock()
	if !baseline.Valid(true) {
		return nil, ErrUnsafe
	}
	boot, e := os.ReadFile("/proc/sys/kernel/random/boot_id")
	if e != nil {
		return nil, e
	}
	m := &Manager{writer: w, baseline: baseline, boot: strings.TrimSpace(string(boot)), now: time.Now, uptime: bootTime}
	m.mu.Lock()
	err := m.load()
	if err == nil {
		m.flush()
	}
	m.mu.Unlock()
	if errors.Is(err, ErrUnsafe) {
		return nil, err
	}
	return m, nil
}
func ManagerOf(logger *slog.Logger) *Manager {
	h, ok := logger.Handler().(*safeHandler)
	if !ok {
		return nil
	}
	return h.manager
}
func (m *Manager) Logger() *slog.Logger {
	return slog.New(&safeHandler{next: slog.NewJSONHandler(m.writer, &slog.HandlerOptions{Level: m}), sink: m.writer, manager: m})
}
func (m *Manager) load() error {
	if m.loaded {
		return nil
	}
	w := m.writer
	w.mu.Lock()
	defer w.mu.Unlock()
	if err := w.prepare(); err != nil {
		m.code = "LOG_POLICY_PERSIST_FAILED"
		return err
	}
	// Reject special files before open; NONBLOCK also closes the FIFO race
	// between Lstat and OpenFile. Recheck the opened descriptor below.
	if st, e := w.root.Lstat(policyFile); e == nil {
		if !regular(st) {
			return ErrUnsafe
		}
	} else if !errors.Is(e, os.ErrNotExist) {
		return e
	}
	f, err := w.root.OpenFile(policyFile, os.O_RDONLY|syscall.O_NOFOLLOW|syscall.O_NONBLOCK, 0)
	if errors.Is(err, os.ErrNotExist) {
		m.loaded = true
		m.code = ""
		return nil
	}
	if err != nil {
		m.code = "LOG_POLICY_PERSIST_FAILED"
		return err
	}
	defer f.Close()
	stat, err := f.Stat()
	if err != nil || !regular(stat) || stat.Size() > 4096 {
		return ErrUnsafe
	}
	raw, err := io.ReadAll(io.LimitReader(f, 4097))
	if err != nil {
		return err
	}
	defer clear(raw)
	var v policyRecord
	d := json.NewDecoder(bytes.NewReader(raw))
	d.DisallowUnknownFields()
	if d.Decode(&v) != nil || d.Decode(new(any)) != io.EOF || !v.Command.Valid() || v.DeadlineBoot < 0 || len(v.BootID) > 64 {
		return ErrUnsafe
	}
	if v.Command.DebugUntil != nil && v.BootID != m.boot {
		m.dirty = !v.Consumed || !v.RestartEnded
		v.Consumed = true
		v.RestartEnded = true
	}
	m.record = &v
	m.loaded = true
	m.code = ""
	w.policy = v.Command.Policy.Local()
	if err = w.maintain(0); err != nil {
		w.fail(err)
	}
	return nil
}
func (m *Manager) persist(v policyRecord) error {
	w := m.writer
	w.mu.Lock()
	defer w.mu.Unlock()
	if err := w.prepare(); err != nil {
		return ErrPolicyPersist
	}
	if st, e := w.root.Lstat(policyFile); e == nil && !regular(st) {
		return ErrUnsafe
	} else if e != nil && !errors.Is(e, os.ErrNotExist) {
		return ErrPolicyPersist
	}
	// Never follow or replace an unknown temporary file left by another writer.
	tmp := policyFile + ".tmp"
	if st, e := w.root.Lstat(tmp); e == nil {
		if !regular(st) {
			return ErrUnsafe
		}
		if e = w.root.Remove(tmp); e != nil {
			return ErrPolicyPersist
		}
	} else if !errors.Is(e, os.ErrNotExist) {
		return ErrPolicyPersist
	}
	f, err := w.root.OpenFile(tmp, os.O_CREATE|os.O_EXCL|os.O_WRONLY|syscall.O_NOFOLLOW, 0600)
	if err != nil {
		return ErrPolicyPersist
	}
	raw, _ := json.Marshal(v)
	_, err = f.Write(append(raw, '\n'))
	if err == nil {
		err = f.Sync()
	}
	closeErr := f.Close()
	if err != nil || closeErr != nil {
		return ErrPolicyPersist
	}
	if err = w.root.Rename(tmp, policyFile); err != nil {
		return ErrPolicyPersist
	}
	dir, err := w.root.Open(".")
	if err != nil {
		return ErrPolicyPersist
	}
	defer dir.Close()
	if dir.Sync() != nil {
		return ErrPolicyPersist
	}
	return nil
}
func (m *Manager) active() bool {
	if m.record == nil || m.record.Command.DebugUntil == nil || m.record.Consumed {
		return false
	}
	rec := m.record
	if rec.BootID != m.boot || m.uptime() < 0 {
		rec.Consumed = true
		rec.RestartEnded = true
		m.dirty = true
		return false
	}
	if !m.now().Before(*rec.Command.DebugUntil) || m.uptime() >= rec.DeadlineBoot {
		rec.Consumed = true
		m.dirty = true
		return false
	}
	return true
}
func (m *Manager) Level() slog.Level {
	m.mu.Lock()
	defer m.mu.Unlock()
	level := m.baseline.Level
	if m.record != nil {
		level = m.record.Command.Policy.Level
		if m.active() {
			level = "debug"
		}
		m.flush()
	}
	var out slog.Level
	_ = out.UnmarshalText([]byte(level))
	return out
}
func (m *Manager) Apply(command ManagedPolicy) (PolicyReport, error) {
	if !command.Valid() {
		return PolicyReport{}, ErrUnsafe
	}
	m.mu.Lock()
	defer m.mu.Unlock()
	if err := m.load(); err != nil {
		return m.report(), ErrPolicyPersist
	}
	if m.record != nil {
		prior := m.record.Command
		if prior.Authority != command.Authority || prior.Revision > command.Revision || prior.Revision == command.Revision && !prior.Equal(command) {
			return m.report(), ErrPolicyConflict
		}
		if prior.Revision == command.Revision {
			m.refresh()
			return m.report(), nil
		}
	}
	rec := policyRecord{Command: command, BootID: m.boot}
	if command.DebugUntil != nil {
		remaining := command.DebugUntil.Sub(m.now())
		if remaining > time.Hour {
			return m.report(), ErrUnsafe
		}
		if remaining <= 0 {
			rec.Consumed = true
		} else {
			up := m.uptime()
			if up < 0 {
				return m.report(), ErrPolicyPersist
			}
			rec.DeadlineBoot = up + remaining.Nanoseconds()
		}
	}
	// The absolute lease is also its identity. Unrelated higher revisions or
	// retransmission must not recompute a longer boot deadline after wall rollback.
	if m.record != nil && m.record.Command.DebugUntil != nil && command.DebugUntil != nil && m.record.Command.DebugUntil.Equal(*command.DebugUntil) {
		rec.BootID = m.record.BootID
		rec.DeadlineBoot = m.record.DeadlineBoot
		rec.Consumed = m.record.Consumed
		rec.RestartEnded = m.record.RestartEnded
	}
	if err := m.persist(rec); err != nil {
		m.code = "LOG_POLICY_PERSIST_FAILED"
		return m.report(), err
	}
	m.record = &rec
	m.dirty = false
	m.retryAt = time.Time{}
	m.code = ""
	m.writer.Reconfigure(command.Policy.Local())
	return m.report(), nil
}

// flush is called while mu is held. Consumers cannot lose a transition by
// observing Consumed before the background worker. An expiry first observed by
// Level/report is saved synchronously; failed saves stay dirty for retry.
func (m *Manager) flush() {
	if !m.dirty || m.record == nil {
		return
	}
	if !m.retryAt.IsZero() && time.Now().Before(m.retryAt) {
		return
	}
	if err := m.persist(*m.record); err != nil {
		m.code = "LOG_POLICY_PERSIST_FAILED"
		m.retryAt = time.Now().Add(time.Second)
		return
	}
	m.dirty = false
	m.retryAt = time.Time{}
	m.code = ""
}
func (m *Manager) refresh() {
	if !m.loaded {
		_ = m.load()
	}
	if m.record != nil {
		_ = m.active()
		m.flush()
		m.writer.Reconfigure(m.record.Command.Policy.Local())
	}
}

func (m *Manager) report() PolicyReport {
	out := PolicyReport{Source: "startup_config", Policy: m.baseline, EffectiveLevel: m.baseline.Level, DebugState: "stopped", ObservedAt: m.now().UTC()}
	if m.record != nil {
		rec := m.record
		out.Authority = rec.Command.Authority
		out.Revision = rec.Command.Revision
		out.Source = "management"
		out.Policy = rec.Command.Policy
		out.EffectiveLevel = out.Policy.Level
		out.DebugUntil = rec.Command.DebugUntil
		if m.active() {
			out.DebugState = "active"
			out.EffectiveLevel = "debug"
		} else if rec.RestartEnded {
			out.DebugState = "restart_ended"
		} else if out.DebugUntil != nil {
			out.DebugState = "expired"
		}
	}
	m.flush()
	status := m.writer.Status()
	out.Logging = PolicyHealth{status.State, status.Code, strconv.FormatUint(status.Dropped, 10)}
	if !m.loaded || m.code != "" {
		out.Logging.State = "degraded"
		out.Logging.Code = "LOG_POLICY_PERSIST_FAILED"
	}
	return out
}
func (m *Manager) Report() PolicyReport {
	m.mu.Lock()
	defer m.mu.Unlock()
	m.refresh()
	return m.report()
}
func (m *Manager) Run(ctx context.Context) {
	tick := time.NewTicker(100 * time.Millisecond)
	defer tick.Stop()
	for {
		select {
		case <-ctx.Done():
			return
		case <-tick.C:
			m.mu.Lock()
			if m.record != nil {
				_ = m.active()
				m.flush()
			}
			m.mu.Unlock()
		}
	}
}

type managerContextKey struct{}

func ContextWithManager(ctx context.Context, m *Manager) context.Context {
	return context.WithValue(ctx, managerContextKey{}, m)
}
func ManagerFromContext(ctx context.Context) *Manager {
	m, _ := ctx.Value(managerContextKey{}).(*Manager)
	return m
}

func PolicyOf(logger *slog.Logger) *PolicyReport {
	m := ManagerOf(logger)
	if m == nil {
		return nil
	}
	r := m.Report()
	return &r
}
