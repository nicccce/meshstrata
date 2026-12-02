package main

import (
	"bytes"
	"encoding/json"
	"errors"
	"golang.org/x/sys/unix"
	"io"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"syscall"
)

var conflict = errors.New("B17_EXISTING_RESOURCE_CONFLICT")

func encode(v any) []byte { b, _ := json.MarshalIndent(v, "", "  "); return append(b, '\n') }
func ancestors(path string) error {
	if !filepath.IsAbs(path) || filepath.Clean(path) != path {
		return conflict
	}
	for p := filepath.Dir(path); ; p = filepath.Dir(p) {
		s, e := os.Lstat(p)
		if e != nil || !s.IsDir() || s.Mode()&os.ModeSymlink != 0 || s.Mode().Perm()&0022 != 0 && s.Mode()&os.ModeSticky == 0 {
			return conflict
		}
		if p == "/" {
			break
		}
	}
	return nil
}
func plain(path string, max int64) ([]byte, os.FileInfo, error) {
	if ancestors(path) != nil {
		return nil, nil, conflict
	}
	f, e := os.OpenFile(path, os.O_RDONLY|syscall.O_NOFOLLOW|syscall.O_NONBLOCK, 0)
	if e != nil {
		return nil, nil, e
	}
	defer f.Close()
	s, e := f.Stat()
	if e != nil || !s.Mode().IsRegular() || s.Size() > max || s.Sys().(*syscall.Stat_t).Nlink != 1 || s.Mode().Perm()&0022 != 0 {
		return nil, nil, conflict
	}
	b, e := io.ReadAll(io.LimitReader(f, max+1))
	if e != nil || len(b) > int(max) {
		return nil, nil, conflict
	}
	return b, s, nil
}
func private(path string, max int64, uid int) ([]byte, error) {
	b, s, e := plain(path, max)
	if e != nil {
		return nil, e
	}
	p, e := os.Lstat(filepath.Dir(path))
	if e != nil || p.Mode().Perm() != 0700 || s.Mode().Perm() != 0600 || int(s.Sys().(*syscall.Stat_t).Uid) != uid || int(p.Sys().(*syscall.Stat_t).Uid) != uid {
		return nil, conflict
	}
	return b, nil
}
func syncdir(path string) error {
	f, e := os.Open(path)
	if e != nil {
		return e
	}
	defer f.Close()
	return f.Sync()
}
func writeNew(path string, data []byte, mode os.FileMode, uid, gid int) error {
	return writeFile(path, data, mode, uid, gid, false)
}
func replace(path string, data []byte, mode os.FileMode, uid, gid int) error {
	return writeFile(path, data, mode, uid, gid, true)
}
func writeFile(path string, data []byte, mode os.FileMode, uid, gid int, allowReplace bool) error {
	if ancestors(path) != nil {
		return conflict
	}
	if old, s, e := plain(path, int64(len(data))+(1<<20)); e == nil {
		st := s.Sys().(*syscall.Stat_t)
		if s.Mode().Perm() != mode || int(st.Uid) != uid || int(st.Gid) != gid {
			return conflict
		}
		if bytes.Equal(old, data) {
			return nil
		}
		if !allowReplace {
			return conflict
		}
	} else if !errors.Is(e, os.ErrNotExist) {
		return conflict
	}
	f, e := os.CreateTemp(filepath.Dir(path), ".b17-write-")
	if e != nil {
		return e
	}
	tmp := f.Name()
	defer os.Remove(tmp)
	if e = f.Chown(uid, gid); e == nil {
		e = f.Chmod(mode)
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
	flag := uint(0)
	if !allowReplace {
		flag = unix.RENAME_NOREPLACE
	}
	if e = unix.Renameat2(unix.AT_FDCWD, tmp, unix.AT_FDCWD, path, flag); e != nil {
		return e
	}
	return syncdir(filepath.Dir(path))
}

const marker = ".meshstrata-controller-install"

func ownedDir(path string, mode os.FileMode, uid, gid int, mark []byte) error {
	if ancestors(path) != nil {
		return conflict
	}
	if s, e := os.Lstat(path); e == nil {
		st := s.Sys().(*syscall.Stat_t)
		b, _, err := plain(filepath.Join(path, marker), 16384)
		if !s.IsDir() || s.Mode().Perm() != mode || int(st.Uid) != uid || int(st.Gid) != gid || err != nil || !bytes.Equal(b, mark) {
			return conflict
		}
		return nil
	} else if !errors.Is(e, os.ErrNotExist) {
		return e
	}
	tmp, e := os.MkdirTemp(filepath.Dir(path), ".b17-dir-")
	if e != nil {
		return e
	}
	defer os.RemoveAll(tmp)
	if e = os.Chown(tmp, uid, gid); e != nil {
		return e
	}
	if e = os.Chmod(tmp, mode); e != nil {
		return e
	}
	if e = writeNew(filepath.Join(tmp, marker), mark, 0600, uid, gid); e != nil {
		return e
	}
	if e = syncdir(tmp); e != nil {
		return e
	}
	if e = unix.Renameat2(unix.AT_FDCWD, tmp, unix.AT_FDCWD, path, unix.RENAME_NOREPLACE); e != nil {
		return e
	}
	return syncdir(filepath.Dir(path))
}
func protectedInput(f *os.File, max int64) ([]byte, error) {
	s, e := f.Stat()
	if e != nil {
		return nil, conflict
	}
	if s.Mode().IsRegular() {
		st := s.Sys().(*syscall.Stat_t)
		uid := int(st.Uid)
		ok := uid == os.Geteuid()
		if n, e := strconv.Atoi(os.Getenv("SUDO_UID")); e == nil {
			ok = ok || uid == n
		}
		path, e := os.Readlink("/proc/self/fd/" + strconv.Itoa(int(f.Fd())))
		if e != nil {
			return nil, conflict
		}
		p, e := os.Lstat(filepath.Dir(path))
		if e != nil || !p.IsDir() || p.Mode().Perm() != 0700 || int(p.Sys().(*syscall.Stat_t).Uid) != uid || s.Mode().Perm() != 0600 || st.Nlink != 1 || !ok {
			return nil, conflict
		}
	} else {
		p, e := os.Readlink("/proc/self/fd/" + strconv.Itoa(int(f.Fd())))
		if e != nil || !strings.HasPrefix(p, "pipe:[") {
			return nil, conflict
		}
	}
	b, e := io.ReadAll(io.LimitReader(f, max+1))
	if e != nil || len(b) > int(max) {
		return nil, conflict
	}
	return b, nil
}
