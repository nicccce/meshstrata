package logging

import (
	"context"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"slices"
	"strconv"
	"strings"
	"sync"
	"syscall"
	"time"

	"github.com/nicccce/meshstrata/internal/localstate"
)

const MaxRecordBytes = 16 << 10

// Policy applies independently to one component's private log stream, including
// its current file. Timestamped filenames preserve the oldest record's age over
// ordinary service restarts; append mtime is deliberately not used for retention.
type Policy struct {
	FileBytes  int64
	Files      int
	TotalBytes int64
	Retention  time.Duration
}

func DefaultPolicy() Policy { return Policy{5 << 20, 4, 20 << 20, 7 * 24 * time.Hour} }
func (p Policy) Validate() error {
	if p.FileBytes <= 0 || p.FileBytes > 1<<30 || p.Files < 1 || p.Files > 1024 || p.TotalBytes <= 0 || p.TotalBytes > 1<<40 || p.Retention < time.Second || p.Retention > 3650*24*time.Hour {
		return errors.New("invalid local log limits")
	}
	return nil
}

var (
	ErrUnsafe     = errors.New("unsafe component log directory or file")
	ErrInUse      = errors.New("component log stream already in use")
	ErrRecordSize = errors.New("log record exceeds configured limits")
)

type Status struct {
	State   string `json:"state"`
	Code    string `json:"code,omitempty"`
	Dropped uint64 `json:"dropped"`
}

type logFile struct {
	name string
	born time.Time
	size int64
	info os.FileInfo
}

// Writer never copies failed records to stderr/journald. I/O failure drops the
// record, records a safe in-memory status, and permits the runtime to continue.
// A subsequent successful write recovers; there is no unbounded memory buffer.
type Writer struct {
	mu             sync.Mutex
	dir, component string
	policy         Policy
	now            func() time.Time
	root           *os.Root
	lock, file     *os.File
	name           string
	born           time.Time
	closed         bool
	status         Status
	wake           chan struct{}
	// An instance-local seam for partial-write/ENOSPC tests; production uses File.Write.
	write func(*os.File, []byte) (int, error)
}

func Open(stateDir, component string, policy Policy) (*Writer, error) {
	return open(stateDir, component, policy, time.Now)
}
func open(stateDir, component string, policy Policy, now func() time.Time) (*Writer, error) {
	if component != "controller" && component != "agent" {
		return nil, ErrUnsafe
	}
	if err := policy.Validate(); err != nil {
		return nil, err
	}
	if !filepath.IsAbs(stateDir) || filepath.Clean(stateDir) != stateDir {
		return nil, ErrUnsafe
	}
	w := &Writer{dir: filepath.Join(stateDir, "logs"), component: component, policy: policy, now: now, status: Status{State: "ready"}, wake: make(chan struct{}, 1), write: func(f *os.File, p []byte) (int, error) { return f.Write(p) }}
	// Service state is already private in ordinary deployments. Match the existing
	// state initialization while refusing symlink ancestors before any chmod.
	for p := stateDir; ; p = filepath.Dir(p) {
		info, err := os.Lstat(p)
		if err == nil && (info.Mode()&os.ModeSymlink != 0 || !info.IsDir() || info.Mode().Perm()&0022 != 0 && info.Mode()&os.ModeSticky == 0) {
			return nil, ErrUnsafe
		}
		if err != nil && !errors.Is(err, os.ErrNotExist) {
			w.fail(err)
			return w, nil
		}
		if p == filepath.Dir(p) {
			break
		}
	}
	if err := localstate.Prepare(stateDir); err != nil {
		w.fail(err)
		return w, nil
	}
	if err := w.maintain(0); err != nil {
		if errors.Is(err, ErrUnsafe) || errors.Is(err, ErrInUse) {
			w.Close()
			return nil, err
		}
		w.fail(err)
	}
	return w, nil
}

func owned(info os.FileInfo) bool {
	stat, ok := info.Sys().(*syscall.Stat_t)
	return ok && stat.Uid == uint32(os.Geteuid())
}
func regular(info os.FileInfo) bool {
	stat, ok := info.Sys().(*syscall.Stat_t)
	return ok && info.Mode().IsRegular() && info.Mode().Perm() == 0600 && owned(info) && stat.Nlink == 1
}
func (w *Writer) prepare() error {
	if w.root != nil {
		return nil
	}
	if err := os.Mkdir(w.dir, 0700); err != nil && !errors.Is(err, os.ErrExist) {
		return err
	}
	info, err := os.Lstat(w.dir)
	if err != nil {
		return err
	}
	if !info.IsDir() || info.Mode()&os.ModeSymlink != 0 || info.Mode().Perm() != 0700 || !owned(info) {
		return ErrUnsafe
	}
	root, err := os.OpenRoot(w.dir)
	if err != nil {
		return err
	}
	lock, err := root.OpenFile("."+w.component+".lock", os.O_CREATE|os.O_RDWR|syscall.O_NOFOLLOW, 0600)
	if err != nil {
		root.Close()
		return err
	}
	stat, err := lock.Stat()
	if err != nil || !regular(stat) {
		lock.Close()
		root.Close()
		return ErrUnsafe
	}
	if err = syscall.Flock(int(lock.Fd()), syscall.LOCK_EX|syscall.LOCK_NB); err != nil {
		lock.Close()
		root.Close()
		return ErrInUse
	}
	w.root, w.lock = root, lock
	return nil
}
func (w *Writer) list() ([]logFile, error) {
	return w.listContext(context.Background(), 0)
}

func (w *Writer) listContext(ctx context.Context, entryLimit int) ([]logFile, error) {
	dir, err := w.root.Open(".")
	if err != nil {
		return nil, err
	}
	defer dir.Close()
	var files []logFile
	seen := 0
	for {
		if err := ctx.Err(); err != nil {
			return nil, err
		}
		entries, err := dir.ReadDir(128)
		if errors.Is(err, io.EOF) {
			break
		}
		if err != nil {
			return nil, err
		}
		seen += len(entries)
		if entryLimit > 0 && seen > entryLimit {
			return nil, ErrTailUnavailable
		}
		for _, entry := range entries {
			name := entry.Name()
			stamp, ok := strings.CutPrefix(name, w.component+".")
			if !ok {
				continue
			}
			stamp, ok = strings.CutSuffix(stamp, ".log")
			if !ok || len(stamp) != 19 {
				continue
			}
			ns, err := strconv.ParseInt(stamp, 10, 64)
			if err != nil || ns <= 0 || stamp[0] < '0' || stamp[0] > '9' {
				continue
			}
			info, err := w.root.Lstat(name)
			if err != nil {
				return nil, err
			}
			if !regular(info) {
				return nil, ErrUnsafe
			}
			files = append(files, logFile{name, time.Unix(0, ns), info.Size(), info})
		}
	}
	slices.SortFunc(files, func(a, b logFile) int { return strings.Compare(a.name, b.name) })
	return files, nil
}
func (w *Writer) closeCurrent() {
	if w.file != nil {
		_ = w.file.Close()
		w.file = nil
	}
	w.name = ""
}
func (w *Writer) remove(file logFile) error {
	info, err := w.root.Lstat(file.name)
	if err != nil {
		return err
	}
	if !regular(info) || !os.SameFile(info, file.info) {
		return ErrUnsafe
	}
	if w.name == file.name {
		w.closeCurrent()
	}
	return w.root.Remove(file.name)
}
func (w *Writer) retained(file logFile, now time.Time) bool {
	return now.Before(file.born.Add(w.policy.Retention)) && !file.born.After(now.Add(time.Second)) &&
		file.size <= w.policy.FileBytes && file.size <= w.policy.TotalBytes
}

func (w *Writer) maintain(incoming int64) error {
	if err := w.prepare(); err != nil {
		return err
	}
	files, err := w.list()
	if err != nil {
		return err
	}
	now := w.now()
	retained := files[:0]
	var total int64
	for _, file := range files {
		if !w.retained(file, now) {
			if err := w.remove(file); err != nil {
				return err
			}
		} else {
			retained = append(retained, file)
			total += file.size
		}
	}
	files = retained
	if w.file != nil {
		info, err := w.root.Lstat(w.name)
		current, e := w.file.Stat()
		if err != nil || e != nil || !regular(info) || !os.SameFile(info, current) {
			w.closeCurrent()
			return ErrUnsafe
		}
	}
	if w.file == nil && len(files) > 0 && incoming > 0 {
		newest := files[len(files)-1]
		if newest.size+incoming <= w.policy.FileBytes {
			file, err := w.root.OpenFile(newest.name, os.O_WRONLY|os.O_APPEND|syscall.O_NOFOLLOW, 0600)
			if err != nil {
				return err
			}
			info, err := file.Stat()
			if err != nil || !regular(info) || !os.SameFile(info, newest.info) {
				file.Close()
				return ErrUnsafe
			}
			w.file, w.name, w.born = file, newest.name, newest.born
		}
	}
	if w.file != nil && incoming > 0 {
		info, err := w.file.Stat()
		if err != nil {
			return err
		}
		if info.Size()+incoming > w.policy.FileBytes {
			w.closeCurrent()
		}
	}
	needed := 0
	if incoming > 0 && w.file == nil {
		needed = 1
	}
	for len(files)+needed > w.policy.Files || total+incoming > w.policy.TotalBytes {
		if len(files) == 0 {
			return ErrRecordSize
		}
		oldest := files[0]
		if err := w.remove(oldest); err != nil {
			return err
		}
		files = files[1:]
		total -= oldest.size
		if incoming > 0 && w.file == nil {
			needed = 1
		}
	}
	if incoming == 0 || w.file != nil {
		return nil
	}
	ns := now.UnixNano()
	if len(files) > 0 && ns <= files[len(files)-1].born.UnixNano() {
		ns = files[len(files)-1].born.UnixNano() + 1
	}
	name := fmt.Sprintf("%s.%019d.log", w.component, ns)
	file, err := w.root.OpenFile(name, os.O_WRONLY|os.O_APPEND|os.O_CREATE|os.O_EXCL|syscall.O_NOFOLLOW, 0600)
	if err != nil {
		return err
	}
	w.file, w.name, w.born = file, name, time.Unix(0, ns)
	w.notify()
	return nil
}
func (w *Writer) fail(err error) {
	code := "LOG_IO_UNAVAILABLE"
	switch {
	case errors.Is(err, syscall.ENOSPC), errors.Is(err, syscall.EDQUOT):
		code = "LOG_NO_SPACE"
	case errors.Is(err, syscall.EFBIG):
		code = "LOG_FILE_LIMIT"
	case errors.Is(err, os.ErrPermission):
		code = "LOG_PERMISSION_DENIED"
	case errors.Is(err, ErrUnsafe):
		code = "LOG_PATH_UNSAFE"
	case errors.Is(err, ErrRecordSize):
		code = "LOG_RECORD_TOO_LARGE"
	}
	w.status.State, w.status.Code = "degraded", code
}
func (w *Writer) Write(data []byte) (int, error) {
	w.mu.Lock()
	defer w.mu.Unlock()
	if w.closed {
		return 0, os.ErrClosed
	}
	if len(data) == 0 {
		return 0, nil
	}
	var err error
	if len(data) > MaxRecordBytes || int64(len(data)) > w.policy.FileBytes || int64(len(data)) > w.policy.TotalBytes {
		err = ErrRecordSize
	} else {
		err = w.maintain(int64(len(data)))
	}
	if err != nil {
		w.status.Dropped++
		w.fail(err)
		return 0, err
	}
	before, err := w.file.Stat()
	if err != nil {
		w.status.Dropped++
		w.fail(err)
		return 0, err
	}
	n, err := w.write(w.file, data)
	if n != len(data) || err != nil {
		if err == nil {
			err = io.ErrShortWrite
		}
		if e := w.file.Truncate(before.Size()); e != nil {
			w.closeCurrent()
		}
		w.status.Dropped++
		w.fail(err)
		return n, err
	}
	w.status.State, w.status.Code = "ready", ""
	return n, nil
}
func (w *Writer) Status() Status { w.mu.Lock(); defer w.mu.Unlock(); return w.status }

// Run removes expired files even when there is no traffic or logging. Each
// expiry deadline comes from the persisted filename, so restarts do not extend it.
func (w *Writer) Run(ctx context.Context) {
	for {
		w.mu.Lock()
		if w.closed {
			w.mu.Unlock()
			return
		}
		err := w.maintain(0)
		if err != nil {
			w.fail(err)
		}
		delay := time.Minute
		if err == nil {
			if files, e := w.list(); e == nil && len(files) > 0 {
				until := files[0].born.Add(w.policy.Retention).Sub(w.now())
				if until < delay {
					delay = until
				}
			}
		}
		w.mu.Unlock()
		if delay <= 0 {
			delay = time.Millisecond
		}
		timer := time.NewTimer(delay)
		select {
		case <-w.wake:
			timer.Stop()
		case <-ctx.Done():
			timer.Stop()
			return
		case <-timer.C:
		}
	}
}
func (w *Writer) notify() {
	select {
	case w.wake <- struct{}{}:
	default:
	}
}

func (w *Writer) Close() error {
	w.mu.Lock()
	defer w.mu.Unlock()
	if w.closed {
		return nil
	}
	w.closed = true
	w.notify()
	w.closeCurrent()
	var err error
	if w.lock != nil {
		err = w.lock.Close()
	}
	if w.root != nil {
		err = errors.Join(err, w.root.Close())
	}
	return err
}

// Reconfigure changes only this owned stream and enforces limits immediately.
func (w *Writer) Reconfigure(policy Policy) error {
	if err := policy.Validate(); err != nil {
		return err
	}
	w.mu.Lock()
	defer w.mu.Unlock()
	if w.closed {
		return os.ErrClosed
	}
	w.policy = policy
	if err := w.maintain(0); err != nil {
		w.fail(err)
		return err
	}
	w.status.State = "ready"
	w.status.Code = ""
	w.notify()
	return nil
}
