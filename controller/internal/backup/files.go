package backup

import (
	"bytes"
	"crypto/rand"
	"encoding/hex"
	"errors"
	"io"
	"os"
	"path/filepath"
	"strings"
	"syscall"

	"golang.org/x/sys/unix"
)

var (
	ErrUnsafe  = errors.New("BACKUP_UNSAFE_PATH_OR_PERMISSIONS")
	ErrBusy    = errors.New("BACKUP_SOURCE_BUSY_OR_RUNTIME_RUNNING")
	ErrInvalid = errors.New("BACKUP_INVALID_OR_WRONG_KEY")
	ErrVersion = errors.New("BACKUP_VERSION_OR_RELEASE_MISMATCH")
	ErrTarget  = errors.New("BACKUP_TARGET_EXISTS_OR_UNSAFE")
)

const maxFile = 256 << 20

func ancestors(path string) error {
	if !filepath.IsAbs(path) || filepath.Clean(path) != path {
		return ErrUnsafe
	}
	for p := filepath.Dir(path); ; p = filepath.Dir(p) {
		s, e := os.Lstat(p)
		if e != nil || !s.IsDir() || s.Mode()&os.ModeSymlink != 0 || s.Mode().Perm()&0022 != 0 && s.Mode()&os.ModeSticky == 0 {
			return ErrUnsafe
		}
		if p == "/" {
			break
		}
	}
	return nil
}
func read(path string, private bool) ([]byte, os.FileInfo, error) {
	if ancestors(path) != nil {
		return nil, nil, ErrUnsafe
	}
	f, e := os.OpenFile(path, os.O_RDONLY|syscall.O_NOFOLLOW|syscall.O_NONBLOCK, 0)
	if e != nil {
		return nil, nil, ErrUnsafe
	}
	defer f.Close()
	s, e := f.Stat()
	if e != nil || !s.Mode().IsRegular() || s.Size() > maxFile || s.Sys().(*syscall.Stat_t).Nlink != 1 || s.Mode().Perm()&0022 != 0 {
		return nil, nil, ErrUnsafe
	}
	if private {
		p, e := os.Lstat(filepath.Dir(path))
		if e != nil || p.Mode().Perm() != 0700 || s.Mode().Perm() != 0600 || p.Sys().(*syscall.Stat_t).Uid != s.Sys().(*syscall.Stat_t).Uid {
			return nil, nil, ErrUnsafe
		}
	}
	b, e := io.ReadAll(io.LimitReader(f, maxFile+1))
	if e != nil || len(b) > maxFile {
		return nil, nil, ErrUnsafe
	}
	return b, s, nil
}
func syncDir(path string) error {
	f, e := os.Open(path)
	if e != nil {
		return e
	}
	defer f.Close()
	return f.Sync()
}
func exclusive(path string, data []byte, mode os.FileMode) error {
	if targetAncestors(path) != nil {
		return ErrTarget
	}
	if _, e := os.Lstat(path); !errors.Is(e, os.ErrNotExist) {
		return ErrTarget
	}
	f, e := os.CreateTemp(filepath.Dir(path), ".meshstrata-backup-write-")
	if e != nil {
		return e
	}
	tmp := f.Name()
	defer os.Remove(tmp)
	if e = f.Chmod(mode); e == nil {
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
		return ErrTarget
	}
	return syncDir(filepath.Dir(path))
}
func Keygen(path string) error {
	dir, e := os.Lstat(filepath.Dir(path))
	if e != nil || !dir.IsDir() || dir.Mode().Perm() != 0700 || dir.Sys().(*syscall.Stat_t).Uid != uint32(os.Geteuid()) {
		return ErrUnsafe
	}
	b := make([]byte, 32)
	defer clear(b)
	if _, e = rand.Read(b); e != nil {
		return e
	}
	return exclusive(path, b, 0600)
}
func keyFile(path string) ([]byte, error) {
	b, s, e := read(path, true)
	if e != nil || len(b) != 32 || s.Sys().(*syscall.Stat_t).Uid != uint32(os.Geteuid()) {
		clear(b)
		return nil, ErrUnsafe
	}
	return b, nil
}
func lockState(path string) (*os.File, error) {
	if ancestors(filepath.Join(path, "process.lock")) != nil {
		return nil, ErrUnsafe
	}
	st, e := os.Lstat(path)
	if e != nil || !st.IsDir() || st.Mode().Perm() != 0700 {
		return nil, ErrUnsafe
	}
	f, e := os.OpenFile(filepath.Join(path, "process.lock"), os.O_RDWR|syscall.O_NOFOLLOW, 0)
	if e != nil {
		return nil, ErrUnsafe
	}
	s, e := f.Stat()
	if e != nil || !s.Mode().IsRegular() || s.Mode().Perm() != 0600 || s.Sys().(*syscall.Stat_t).Nlink != 1 {
		f.Close()
		return nil, ErrUnsafe
	}
	if unix.Flock(int(f.Fd()), unix.LOCK_EX|unix.LOCK_NB) != nil {
		f.Close()
		return nil, ErrBusy
	}
	return f, nil
}
func validRelative(path string) bool {
	return path != "" && filepath.ToSlash(filepath.Clean(path)) == path && !filepath.IsAbs(path) && path != "." && path != ".." && !strings.HasPrefix(path, "../") && !strings.Contains(path, "\\")
}
func randomID() string {
	b := make([]byte, 16)
	if _, e := rand.Read(b); e != nil {
		return ""
	}
	return hex.EncodeToString(b)
}
func eraseFiles(files map[string][]byte) {
	for _, b := range files {
		clear(b)
	}
}
func equal(a, b []byte) bool { return bytes.Equal(a, b) }

// Root/admin publication paths must not sit beneath another account's mutable
// directory. Source trees may belong to service UIDs; publication parents may
// belong only to root or the acting administrator.
func targetAncestors(path string) error {
	if ancestors(path) != nil {
		return ErrTarget
	}
	for p := filepath.Dir(path); ; p = filepath.Dir(p) {
		st, e := os.Lstat(p)
		if e != nil {
			return ErrTarget
		}
		uid := st.Sys().(*syscall.Stat_t).Uid
		if uid != 0 && uid != uint32(os.Geteuid()) {
			return ErrTarget
		}
		if p == "/" {
			break
		}
	}
	return nil
}
