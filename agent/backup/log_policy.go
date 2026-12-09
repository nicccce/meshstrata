package backup

import (
	"bytes"
	"encoding/json"
	"io"
	"os"
	"path/filepath"
	"regexp"
	"syscall"

	"github.com/nicccce/meshstrata/internal/control"
	"github.com/nicccce/meshstrata/internal/logging"
)

// ManagedLogPolicy is control state, unlike the adjacent disposable log stream.
// This recovery projection mirrors logging's private on-disk format. Preserve
// its bytes; never create a new lease or change the accepted authority/revision.
const ManagedLogPolicy = "logs/.managed-policy.json"

type LogPolicyState struct {
	Command      logging.ManagedPolicy `json:"command"`
	BootID       string                `json:"boot_id"`
	DeadlineBoot int64                 `json:"deadline_boot_ns"`
	Consumed     bool                  `json:"consumed"`
	RestartEnded bool                  `json:"restart_ended"`
}

var bootID = regexp.MustCompile(`^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$`)

func requiredObject(raw []byte, names ...string) bool {
	var fields map[string]json.RawMessage
	if json.Unmarshal(raw, &fields) != nil || len(fields) != len(names) {
		return false
	}
	for _, name := range names {
		value, ok := fields[name]
		if !ok || bytes.Equal(bytes.TrimSpace(value), []byte("null")) && name != "debug_until" {
			return false
		}
	}
	return true
}

func DecodeLogPolicy(raw []byte) (LogPolicyState, error) {
	var state LogPolicyState
	if len(raw) == 0 || len(raw) > 4096 || !control.UniqueJSON(raw) || !requiredObject(raw, "command", "boot_id", "deadline_boot_ns", "consumed", "restart_ended") {
		return state, ErrInvalid
	}
	d := json.NewDecoder(bytes.NewReader(raw))
	d.DisallowUnknownFields()
	if d.Decode(&state) != nil || d.Decode(new(any)) != io.EOF || !state.Command.Valid() || !bootID.MatchString(state.BootID) || state.DeadlineBoot < 0 {
		return state, ErrInvalid
	}
	for _, c := range state.Command.Authority {
		if c < 33 || c > 126 {
			return state, ErrInvalid
		}
	}
	var fields map[string]json.RawMessage
	_ = json.Unmarshal(raw, &fields)
	if !requiredObject(fields["command"], "authority", "revision", "policy", "debug_until") {
		return state, ErrInvalid
	}
	var command map[string]json.RawMessage
	_ = json.Unmarshal(fields["command"], &command)
	if !requiredObject(command["policy"], "level", "file_bytes", "files", "total_bytes", "retention_seconds") {
		return state, ErrInvalid
	}
	if state.RestartEnded && !state.Consumed || state.Command.DebugUntil == nil && (state.DeadlineBoot != 0 || state.Consumed || state.RestartEnded) || state.Command.DebugUntil != nil && !state.Consumed && state.DeadlineBoot == 0 {
		return state, ErrInvalid
	}
	return state, nil
}

// ReadLogPolicy reads only the named control file. Missing state is a valid
// startup baseline. Unknown stream files, lock files and temp files are not read.
func ReadLogPolicy(stateDir string) ([]byte, error) {
	state, err := os.Lstat(stateDir)
	if err != nil || !state.IsDir() || state.Mode().Perm() != 0700 {
		return nil, ErrInvalid
	}
	uid := state.Sys().(*syscall.Stat_t).Uid
	dir := filepath.Join(stateDir, "logs")
	info, err := os.Lstat(dir)
	if os.IsNotExist(err) {
		return nil, nil
	}
	if err != nil || !info.IsDir() || info.Mode().Perm() != 0700 || info.Sys().(*syscall.Stat_t).Uid != uid {
		return nil, ErrInvalid
	}
	root, err := os.OpenRoot(dir)
	if err != nil {
		return nil, ErrInvalid
	}
	defer root.Close()
	opened, err := root.Stat(".")
	if err != nil || !os.SameFile(info, opened) {
		return nil, ErrInvalid
	}
	f, err := root.OpenFile(".managed-policy.json", os.O_RDONLY|syscall.O_NOFOLLOW|syscall.O_NONBLOCK, 0)
	if os.IsNotExist(err) {
		return nil, nil
	}
	if err != nil {
		return nil, ErrInvalid
	}
	defer f.Close()
	meta, err := f.Stat()
	if err != nil || !meta.Mode().IsRegular() || meta.Mode().Perm() != 0600 || meta.Size() > 4096 || meta.Sys().(*syscall.Stat_t).Uid != uid || meta.Sys().(*syscall.Stat_t).Nlink != 1 {
		return nil, ErrInvalid
	}
	raw, err := io.ReadAll(io.LimitReader(f, 4097))
	if err != nil {
		return nil, ErrInvalid
	}
	if _, err = DecodeLogPolicy(raw); err != nil {
		clear(raw)
		return nil, err
	}
	return raw, nil
}
