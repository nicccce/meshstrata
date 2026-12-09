package backup

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"net"
	"os"
	"path/filepath"
	"sort"
	"strconv"
	"strings"
	"syscall"
	"time"

	agentbackup "github.com/nicccce/meshstrata/agent/backup"
	"github.com/nicccce/meshstrata/installer/node"
	"github.com/nicccce/meshstrata/internal/config"
	protocol "github.com/nicccce/meshstrata/internal/control"
	"golang.org/x/sys/unix"
)

func controlUnique(raw []byte) bool { return protocol.UniqueJSON(raw) }

type Options struct {
	Config                                                         string
	AgentConfigs                                                   []string
	ReleaseDir, TrustKey, TrustSHA, KeyFile, Output, Input, Target string
	ControllerBinary, ControllerSHA256                             string
	Stopped, RollbackAcknowledged, OriginalNodePathsAcknowledged   bool
}
type NodeView struct {
	NodeID            string `json:"node_id"`
	Image             string `json:"image"`
	RequiredStatePath string `json:"required_state_path"`
}
type Result struct {
	Action                   string     `json:"action"`
	BackupID                 string     `json:"backup_id"`
	SnapshotAt               time.Time  `json:"snapshot_at"`
	ArchiveSHA256            string     `json:"archive_sha256"`
	Components               int        `json:"components"`
	Target                   string     `json:"target,omitempty"`
	ElapsedMS                int64      `json:"elapsed_ms"`
	NodeViews                []NodeView `json:"node_views,omitempty"`
	AdminSessionsInvalidated bool       `json:"admin_sessions_invalidated"`
}

func owner(s os.FileInfo) Owner {
	st := s.Sys().(*syscall.Stat_t)
	return Owner{UID: int(st.Uid), GID: int(st.Gid)}
}
func release(o Options) (*node.Package, int, error) {
	p, e := node.Verify(o.ReleaseDir, o.TrustKey, o.TrustSHA)
	if e != nil {
		return nil, 0, ErrVersion
	}
	var inv map[string]string
	if json.Unmarshal(p.Files["source-files.json"], &inv) != nil {
		return nil, 0, ErrVersion
	}
	n, e := releaseSchema(inv)
	if e != nil {
		return nil, 0, ErrVersion
	}
	return p, n, e
}

// A composite RC may deploy a separately reviewed UI Controller while keeping
// the original node package intact. Bind that executable explicitly; never
// describe the compatibility package's older Controller as the deployed one.
func controllerHash(o Options, p *node.Package) (string, error) {
	if o.ControllerBinary == "" && o.ControllerSHA256 == "" {
		return node.Hash(p.Files["meshstrata-controller"]), nil
	}
	if o.ControllerBinary == "" || len(o.ControllerSHA256) != 64 {
		return "", ErrVersion
	}
	b, _, e := read(o.ControllerBinary, false)
	defer clear(b)
	if e != nil || node.Hash(b) != o.ControllerSHA256 {
		return "", ErrVersion
	}
	return o.ControllerSHA256, nil
}
func separated(key, archive string) bool {
	a := filepath.Dir(key)
	b := filepath.Dir(archive)
	return a != b && !strings.HasPrefix(a, b+"/") && !strings.HasPrefix(b, a+"/")
}
func sourceConfig(path, role, id string) (Component, []byte, string, error) {
	b, s, e := read(path, false)
	if e != nil {
		return Component{}, nil, "", e
	}
	if s.Mode().Perm()&^0644 != 0 || s.Mode().Perm()&0400 == 0 {
		return Component{}, nil, "", ErrUnsafe
	}
	c := Component{ID: id, Role: role, ConfigOwner: owner(s), ConfigMode: uint32(s.Mode().Perm())}
	var state string
	if role == "controller" {
		var cfg config.Controller
		if strict(b, &cfg) != nil || cfg.Secure == nil {
			return c, nil, "", ErrInvalid
		}
		state = cfg.StateDir
	} else {
		var cfg config.Agent
		if strict(b, &cfg) != nil || cfg.Control == nil || cfg.Runtime == nil {
			return c, nil, "", ErrInvalid
		}
		state = cfg.StateDir
		c.NodeID = cfg.Control.NodeID
	}
	state, e = filepath.Abs(state)
	if e != nil || ancestors(filepath.Join(state, "x")) != nil {
		return c, nil, "", ErrUnsafe
	}
	st, e := os.Lstat(state)
	if e != nil || !st.IsDir() || st.Mode().Perm() != 0700 {
		return c, nil, "", ErrUnsafe
	}
	c.SourceState = state
	c.StateOwner = owner(st)
	if !readableBy(c.ConfigOwner, c.ConfigMode, c.StateOwner) {
		return c, nil, "", ErrUnsafe
	}
	return c, b, state, nil
}
func add(b *bundle, name string, data []byte) error {
	if !validRelative(name) || b.Files[name] != nil {
		return ErrInvalid
	}
	b.Files[name] = data
	return nil
}
func asset(b *bundle, component string, index *int, path string, expectedUID int) (string, error) {
	data, st, e := read(path, true)
	if e == nil && owner(st).UID != expectedUID {
		return "", ErrUnsafe
	}
	if e != nil {
		return "", e
	}
	name := fmt.Sprintf("%s/files/f%03d", component, *index)
	*index++
	if add(b, name, data) != nil {
		return "", ErrInvalid
	}
	return "@/" + name, nil
}
func collectConfig(b *bundle, c Component, raw []byte, p *node.Package) error {
	n := 0
	if c.Role == "controller" {
		var cfg config.Controller
		if strict(raw, &cfg) != nil {
			return ErrInvalid
		}
		cfg.StateDir = "@/" + c.ID + "/state"
		s := cfg.Secure
		var e error
		for _, ptr := range []*string{&s.TLSCertFile, &s.TLSKeyFile, &s.WebCAFile} {
			*ptr, e = asset(b, c.ID, &n, *ptr, c.StateOwner.UID)
			if e != nil {
				return e
			}
		}
		ids := []string{}
		for id := range s.KeyFiles {
			ids = append(ids, id)
		}
		sort.Strings(ids)
		for _, id := range ids {
			s.KeyFiles[id], e = asset(b, c.ID, &n, s.KeyFiles[id], c.StateOwner.UID)
			if e != nil {
				return e
			}
		}
		// An initialized recovery never re-opens first-install bootstrap or carries
		// the one-use proof. The administrator row/hash and initialized bit remain.
		s.BootstrapFile = ""
		return add(b, c.ID+"/config.json", jsonBytes(cfg))
	}
	var cfg config.Agent
	if strict(raw, &cfg) != nil {
		return ErrInvalid
	}
	binary, _, e := read(cfg.Runtime.MihomoBinary, false)
	if e != nil || hash(binary) != p.Manifest.MihomoSHA256 {
		return ErrVersion
	}
	cfg.StateDir = "@/" + c.ID + "/state"
	cfg.Control.TokenFile = ""
	cfg.Control.CAFile, e = asset(b, c.ID, &n, cfg.Control.CAFile, c.StateOwner.UID)
	if e != nil {
		return e
	}
	cfg.Runtime.MihomoBinary = "@release/mihomo"
	return add(b, c.ID+"/config.json", jsonBytes(cfg))
}
func kernelStopped(state string) error {
	for _, path := range []string{filepath.Join(state, "health.sock"), filepath.Join(state, "runtime/api/m.sock")} {
		c, e := net.DialTimeout("unix", path, 300*time.Millisecond)
		if e == nil {
			c.Close()
			return ErrBusy
		}
		if !errors.Is(e, os.ErrNotExist) && !errors.Is(e, syscall.ECONNREFUSED) {
			return ErrBusy
		}
	}
	path := filepath.Join(state, "runtime/process/kernel-process.json")
	b, _, e := read(path, true)
	if errors.Is(e, ErrUnsafe) {
		if _, x := os.Lstat(path); errors.Is(x, os.ErrNotExist) {
			return nil
		}
		return ErrInvalid
	}
	if e != nil {
		return e
	}
	var record struct {
		PID   int
		Start string
		Boot  string
	}
	if json.Unmarshal(b, &record) != nil || record.PID <= 0 {
		return ErrInvalid
	}
	boot, e := os.ReadFile("/proc/sys/kernel/random/boot_id")
	if e != nil {
		return ErrBusy
	}
	if strings.TrimSpace(string(boot)) != record.Boot {
		return nil
	}
	stat, e := os.ReadFile("/proc/" + strconv.Itoa(record.PID) + "/stat")
	if errors.Is(e, os.ErrNotExist) {
		return nil
	}
	if e != nil {
		return ErrBusy
	}
	cut := strings.LastIndex(string(stat), ") ")
	if cut < 0 {
		return ErrBusy
	}
	fields := strings.Fields(string(stat[cut+2:]))
	if len(fields) < 20 {
		return ErrBusy
	}
	if fields[19] == record.Start && fields[0] != "Z" {
		return ErrBusy
	}
	return nil
}
func collectState(b *bundle, c Component) error {
	return filepath.WalkDir(c.SourceState, func(path string, d os.DirEntry, walkErr error) error {
		if walkErr != nil {
			return ErrUnsafe
		}
		rel, e := filepath.Rel(c.SourceState, path)
		if e != nil {
			return ErrUnsafe
		}
		dest := c.ID + "/state"
		if rel != "." {
			dest += "/" + filepath.ToSlash(rel)
		}
		if d.Type()&os.ModeSymlink != 0 {
			return ErrUnsafe
		}
		if d.IsDir() {
			// B16 logs are bounded operational output, not identity/checkpoint
			// state. Restore keeps policy and lets the logger create a fresh stream.
			if rel == "logs" {
				return filepath.SkipDir
			}
			b.Manifest.Directories = append(b.Manifest.Directories, dest)
			if rel == "runtime/process" {
				return filepath.SkipDir
			}
			return nil
		}
		if d.Name() == "process.lock" || d.Name() == "checkpoint.lock" || d.Name() == "health.sock" || rel == "runtime/api/m.sock" {
			return nil
		}
		if !d.Type().IsRegular() {
			return ErrUnsafe
		}
		data, info, e := read(path, true)
		if e == nil && owner(info).UID != c.StateOwner.UID {
			return ErrUnsafe
		}
		if e != nil {
			return e
		}
		return add(b, dest, data)
	})
}
func enumerate(b *bundle) {
	b.Manifest.Files = nil
	names := []string{}
	for n := range b.Files {
		names = append(names, n)
	}
	sort.Strings(names)
	for _, n := range names {
		b.Manifest.Files = append(b.Manifest.Files, Entry{Path: n, Size: len(b.Files[n]), SHA256: hash(b.Files[n])})
	}
	sort.Strings(b.Manifest.Directories)
}
func Backup(ctx context.Context, o Options) (Result, error) {
	start := timeNow()
	r := Result{Action: "backup"}
	if !o.Stopped || o.Config == "" && len(o.AgentConfigs) == 0 || len(o.AgentConfigs) > 16 || !separated(o.KeyFile, o.Output) {
		return r, ErrUnsafe
	}
	p, versions, e := release(o)
	if e != nil {
		return r, e
	}
	defer eraseFiles(p.Files)
	return backupVerified(ctx, o, p, versions, start)
}

func backupVerified(ctx context.Context, o Options, p *node.Package, versions int, start time.Time) (Result, error) {
	r := Result{Action: "backup"}
	controllerSHA, e := controllerHash(o, p)
	if e != nil {
		return r, e
	}
	key, e := keyFile(o.KeyFile)
	if e != nil {
		return r, e
	}
	defer clear(key)
	parent, e := os.Lstat(filepath.Dir(o.Output))
	if e != nil || parent.Mode().Perm() != 0700 {
		return r, ErrUnsafe
	}
	if _, e = os.Lstat(o.Output); !errors.Is(e, os.ErrNotExist) {
		return r, ErrTarget
	}
	b := bundle{Files: map[string][]byte{}, Manifest: Manifest{Contract: contract, ID: randomID(), ReleaseSHA256: p.Digest, BuildCommit: p.Manifest.BuildCommit, ControllerSHA256: controllerSHA, AgentSHA256: node.Hash(p.Files["meshstrata-agent"])}}
	if versions == 15 {
		b.Manifest.ReleaseSchema = versions
	}
	defer eraseFiles(b.Files)
	configs := [][]byte{}
	paths := []string{}
	inputs := append([]string{}, o.AgentConfigs...)
	offset := 0
	if o.Config != "" {
		inputs = append([]string{o.Config}, inputs...)
		offset = 1
	}
	for i, path := range inputs {
		role, id := "agent", fmt.Sprintf("agent-%03d", i-offset)
		if offset == 1 && i == 0 {
			role, id = "controller", "controller"
		}
		c, raw, state, e := sourceConfig(path, role, id)
		if e != nil {
			return r, e
		}
		b.Manifest.Components = append(b.Manifest.Components, c)
		configs = append(configs, raw)
		paths = append(paths, state)
	}
	sorted := append([]string{}, paths...)
	sort.Strings(sorted)
	for i, path := range sorted {
		if i > 0 && (path == sorted[i-1] || strings.HasPrefix(path, sorted[i-1]+"/")) {
			return r, ErrUnsafe
		}
	}
	locks := []*os.File{}
	defer func() {
		for _, f := range locks {
			f.Close()
		}
	}()
	for _, state := range sorted {
		f, e := lockState(state)
		if e != nil {
			return r, e
		}
		locks = append(locks, f)
	}
	for _, c := range b.Manifest.Components {
		if c.Role == "agent" {
			if e = kernelStopped(c.SourceState); e != nil {
				return r, e
			}
		}
	}
	for i, c := range b.Manifest.Components {
		if e = collectLogPolicy(&b, i, versions); e != nil {
			return r, e
		}
		if e = collectConfig(&b, c, configs[i], p); e != nil {
			return r, e
		}
		if c.Role == "agent" {
			if e = collectState(&b, c); e != nil {
				return r, e
			}
		}
	}
	scratch, e := os.MkdirTemp("", "msb-")
	if e != nil {
		return r, e
	}
	defer os.RemoveAll(scratch)
	if hasController(b.Manifest) {
		snapshot := filepath.Join(scratch, "snapshot.db")
		for _, suffix := range []string{"", "-wal", "-shm"} {
			path := filepath.Join(paths[0], "controller.db"+suffix)
			st, err := os.Lstat(path)
			if suffix != "" && errors.Is(err, os.ErrNotExist) {
				continue
			}
			if err != nil || !st.Mode().IsRegular() || st.Sys().(*syscall.Stat_t).Nlink != 1 || st.Mode().Perm()&0022 != 0 || owner(st).UID != b.Manifest.Components[0].StateOwner.UID {
				return r, ErrUnsafe
			}
		}
		if e = snapshotDB(ctx, filepath.Join(paths[0], "controller.db"), snapshot); e != nil {
			return r, e
		}
		if e = os.Chmod(snapshot, 0600); e != nil {
			return r, e
		}
		data, _, e := read(snapshot, true)
		if e != nil {
			return r, e
		}
		b.Files["controller/state/controller.db"] = data
	}
	b.Manifest.SnapshotAt = timeNow().UTC()
	if e = stageFiles(scratch, b, o.ReleaseDir); e != nil {
		return r, e
	}
	info, e := validate(ctx, scratch, b.Manifest, versions)
	if e != nil {
		return r, e
	}
	b.Manifest.Database = info
	enumerate(&b)
	encrypted, e := pack(b, key)
	if e != nil {
		return r, e
	}
	if e = ctx.Err(); e != nil {
		return r, e
	}
	if e = exclusive(o.Output, encrypted, 0600); e != nil {
		return r, e
	}
	r.BackupID = b.Manifest.ID
	r.SnapshotAt = b.Manifest.SnapshotAt
	r.ArchiveSHA256 = hash(encrypted)
	r.Components = len(b.Manifest.Components)
	r.ElapsedMS = timeNow().Sub(start).Milliseconds()
	return r, nil
}
func relocate(path, root string, files map[string][]byte) (string, error) {
	if !strings.HasPrefix(path, "@/") || !validRelative(path[2:]) {
		return "", ErrInvalid
	}
	if _, ok := files[path[2:]]; !ok && !strings.HasSuffix(path, "/state") {
		return "", ErrInvalid
	}
	return filepath.Join(root, filepath.FromSlash(path[2:])), nil
}
func configAt(raw []byte, role, root, releaseDir string, files map[string][]byte) ([]byte, error) {
	if role == "controller" {
		var cfg config.Controller
		if strict(raw, &cfg) != nil || cfg.Secure == nil {
			return nil, ErrInvalid
		}
		var e error
		cfg.StateDir, e = relocate(cfg.StateDir, root, files)
		if e != nil {
			return nil, e
		}
		s := cfg.Secure
		if s.BootstrapFile != "" {
			return nil, ErrInvalid
		}
		for _, ptr := range []*string{&s.TLSCertFile, &s.TLSKeyFile, &s.WebCAFile} {
			*ptr, e = relocate(*ptr, root, files)
			if e != nil {
				return nil, e
			}
		}
		for id, path := range s.KeyFiles {
			s.KeyFiles[id], e = relocate(path, root, files)
			if e != nil {
				return nil, e
			}
		}
		return jsonBytes(cfg), nil
	}
	var cfg config.Agent
	if strict(raw, &cfg) != nil || cfg.Control == nil || cfg.Runtime == nil || cfg.Control.TokenFile != "" || cfg.Runtime.MihomoBinary != "@release/mihomo" {
		return nil, ErrInvalid
	}
	var e error
	cfg.StateDir, e = relocate(cfg.StateDir, root, files)
	if e != nil {
		return nil, e
	}
	cfg.Control.CAFile, e = relocate(cfg.Control.CAFile, root, files)
	if e != nil {
		return nil, e
	}
	cfg.Runtime.MihomoBinary = filepath.Join(releaseDir, "mihomo")
	if len(cfg.RuntimeSocketPath()) > 100 {
		return nil, ErrUnsafe
	}
	return jsonBytes(cfg), nil
}
func stageFiles(root string, b bundle, releaseDir string, configRoots ...string) error {
	configRoot := root
	if len(configRoots) > 0 {
		configRoot = configRoots[0]
	}
	for _, dir := range b.Manifest.Directories {
		if !validRelative(dir) {
			return ErrInvalid
		}
		if e := os.MkdirAll(filepath.Join(root, filepath.FromSlash(dir)), 0700); e != nil {
			return e
		}
	}
	names := []string{}
	for name := range b.Files {
		names = append(names, name)
	}
	sort.Strings(names)
	for _, name := range names {
		if !validRelative(name) {
			return ErrInvalid
		}
		dest := filepath.Join(root, filepath.FromSlash(name))
		if e := os.MkdirAll(filepath.Dir(dest), 0700); e != nil {
			return e
		}
		if e := os.WriteFile(dest, b.Files[name], 0600); e != nil {
			return e
		}
	}
	for _, c := range b.Manifest.Components {
		raw, e := configAt(b.Files[c.ID+"/config.json"], c.Role, configRoot, releaseDir, b.Files)
		if e != nil {
			return e
		}
		if e = os.WriteFile(filepath.Join(root, c.ID, "config.json"), raw, 0600); e != nil {
			return e
		}
	}
	return nil
}
func hasController(m Manifest) bool {
	return len(m.Components) > 0 && m.Components[0].ID == "controller" && m.Components[0].Role == "controller"
}
func validate(ctx context.Context, root string, m Manifest, versions int) (DatabaseInfo, error) {
	var info DatabaseInfo
	if len(m.Components) < 1 || len(m.Components) > 17 {
		return info, ErrInvalid
	}
	var cfg config.Controller
	var e error
	offset := 0
	if hasController(m) {
		offset = 1
		cfg, e = config.LoadController(filepath.Join(root, "controller/config.json"))
		if e != nil {
			return info, ErrInvalid
		}
		info, e = inspectDB(ctx, filepath.Join(cfg.StateDir, "controller.db"), cfg, versions)
		if e != nil {
			return info, e
		}
	}
	if e = validateLogPolicies(root, m, versions, info.InstanceID); e != nil {
		return info, e
	}
	for i, c := range m.Components {
		if offset == 1 && i == 0 {
			continue
		}
		if c.ID != fmt.Sprintf("agent-%03d", i-offset) || c.Role != "agent" {
			return info, ErrInvalid
		}
		a, e := config.LoadAgent(filepath.Join(root, c.ID, "config.json"))
		if e != nil {
			return info, ErrInvalid
		}
		node, e := agentbackup.Validate(ctx, a, c.SourceState)
		if e != nil || node.NodeID != c.NodeID {
			return info, ErrInvalid
		}
		if offset == 1 && (node.CAFingerprint != info.ManagementCA || !nodeKnown(ctx, filepath.Join(cfg.StateDir, "controller.db"), node.NodeID, node.CertificateSHA256, node.Epoch)) {
			return info, ErrInvalid
		}
	}
	return info, nil
}
func layoutValid(b bundle) bool {
	roots := map[string]bool{}
	offset := 0
	if hasController(b.Manifest) {
		offset = 1
	}
	for i, c := range b.Manifest.Components {
		expected := fmt.Sprintf("agent-%03d", i-offset)
		if offset == 1 && i == 0 {
			expected = "controller"
		}
		if c.ID != expected || c.StateOwner.UID < 0 || c.StateOwner.GID < 0 || c.ConfigOwner.UID < 0 || c.ConfigOwner.GID < 0 || c.ConfigMode&^0644 != 0 || c.ConfigMode&0400 == 0 {
			return false
		}
		roots[c.ID] = true
	}
	for name := range b.Files {
		first, _, ok := strings.Cut(name, "/")
		if !ok || !roots[first] || strings.Contains(name, "/process.lock") || strings.Contains(name, "/runtime/process/") || strings.HasSuffix(name, ".sock") {
			return false
		}
		if strings.Contains(name, "/state/logs/") && name != first+"/state/"+agentbackup.ManagedLogPolicy {
			return false
		}
	}
	for _, name := range b.Manifest.Directories {
		first, _, ok := strings.Cut(name, "/")
		if !ok || !roots[first] || !validRelative(name) {
			return false
		}
		if strings.Contains(name+"/", "/state/logs/") && name != first+"/state/logs" {
			return false
		}
	}
	return true
}
func Restore(ctx context.Context, o Options) (Result, error) {
	start := timeNow()
	r := Result{Action: "restore"}
	if !o.RollbackAcknowledged || !separated(o.KeyFile, o.Input) || targetAncestors(o.Target) != nil {
		return r, ErrUnsafe
	}
	if _, e := os.Lstat(o.Target); !errors.Is(e, os.ErrNotExist) {
		return r, ErrTarget
	}
	p, versions, e := release(o)
	if e != nil {
		return r, e
	}
	defer eraseFiles(p.Files)
	return restoreVerified(ctx, o, p, versions, start)
}

// The public entry authenticates the exact signed release before entering this
// pipeline. Keeping publication separate also permits small recovery fixtures
// to exercise empty-target restore without manufacturing a release package.
func restoreVerified(ctx context.Context, o Options, p *node.Package, versions int, start time.Time) (Result, error) {
	r := Result{Action: "restore"}
	key, e := keyFile(o.KeyFile)
	if e != nil {
		return r, e
	}
	defer clear(key)
	raw, _, e := read(o.Input, true)
	if e != nil {
		return r, e
	}
	b, e := unpack(raw, key)
	if e != nil {
		return r, e
	}
	defer eraseFiles(b.Files)
	m := b.Manifest
	if len(m.Components) > 0 && (len(m.Components) > 1 || !hasController(m)) && !o.OriginalNodePathsAcknowledged {
		return r, ErrUnsafe
	}
	controllerSHA, e := controllerHash(o, p)
	if e != nil {
		return r, e
	}
	if m.ReleaseSHA256 != p.Digest || m.BuildCommit != p.Manifest.BuildCommit || m.ControllerSHA256 != controllerSHA || m.AgentSHA256 != node.Hash(p.Files["meshstrata-agent"]) {
		return r, ErrVersion
	}
	if !layoutValid(b) {
		return r, ErrInvalid
	}
	for _, c := range m.Components {
		if !traversableTarget(o.Target, c.StateOwner) {
			return r, ErrTarget
		}
	}
	validation, e := os.MkdirTemp("", "msr-")
	if e != nil {
		return r, e
	}
	defer os.RemoveAll(validation)
	if e = stageFiles(validation, b, o.ReleaseDir); e != nil {
		return r, e
	}
	info, e := validate(ctx, validation, m, versions)
	if e != nil {
		return r, e
	}
	if !equal(jsonBytes(info), jsonBytes(m.Database)) {
		return r, ErrInvalid
	}
	stage, e := os.MkdirTemp(filepath.Dir(o.Target), ".meshstrata-restore-")
	if e != nil {
		return r, e
	}
	defer os.RemoveAll(stage)
	if e = stageFiles(stage, b, o.ReleaseDir, o.Target); e != nil {
		return r, e
	}
	if hasController(m) {
		if e = clearSessions(ctx, filepath.Join(stage, "controller/state/controller.db")); e != nil {
			return r, e
		}
	}
	// Only destination paths change. All pins, identities, private material,
	// encrypted checkpoints/tombstones/clock floors retain their exact bytes.
	for _, c := range m.Components {
		cfg, e := configAt(b.Files[c.ID+"/config.json"], c.Role, o.Target, o.ReleaseDir, b.Files)
		if e != nil {
			return r, e
		}
		if c.Role == "agent" {
			if !filepath.IsAbs(c.SourceState) || filepath.Clean(c.SourceState) != c.SourceState || c.SourceState == "/" {
				return r, ErrUnsafe
			}
			var agent config.Agent
			if strict(cfg, &agent) != nil {
				return r, ErrInvalid
			}
			agent.StateDir = c.SourceState
			if len(agent.RuntimeSocketPath()) > 100 {
				return r, ErrUnsafe
			}
			cfg = jsonBytes(agent)
			r.NodeViews = append(r.NodeViews, NodeView{NodeID: c.NodeID, Image: filepath.Join(o.Target, c.ID, "state"), RequiredStatePath: c.SourceState})
		}
		if e = os.WriteFile(filepath.Join(stage, c.ID, "config.json"), cfg, 0600); e != nil {
			return r, e
		}
	}
	if e = os.WriteFile(filepath.Join(stage, "restore-receipt.json"), jsonBytes(Result{Action: "restore", BackupID: m.ID, SnapshotAt: m.SnapshotAt, ArchiveSHA256: hash(raw), Components: len(m.Components), Target: o.Target, AdminSessionsInvalidated: hasController(m), NodeViews: r.NodeViews}), 0600); e != nil {
		return r, e
	}
	if e = finalize(stage, m.Components); e != nil {
		return r, e
	}
	if e = ctx.Err(); e != nil {
		return r, e
	}
	if e = unix.Renameat2(unix.AT_FDCWD, stage, unix.AT_FDCWD, o.Target, unix.RENAME_NOREPLACE); e != nil {
		return r, ErrTarget
	}
	if e = syncDir(filepath.Dir(o.Target)); e != nil {
		return r, e
	}
	r.BackupID = m.ID
	r.SnapshotAt = m.SnapshotAt
	r.ArchiveSHA256 = hash(raw)
	r.Components = len(m.Components)
	r.Target = o.Target
	r.AdminSessionsInvalidated = hasController(m)
	r.ElapsedMS = timeNow().Sub(start).Milliseconds()
	return r, nil
}
func finalize(stage string, components []Component) error {
	// fsync all bytes before re-owning files. A service account may traverse only
	// its private state/keys; it cannot replace the root-owned approval directory.
	if e := filepath.WalkDir(stage, func(path string, d os.DirEntry, e error) error {
		if e != nil {
			return e
		}
		if d.Type()&os.ModeSymlink != 0 {
			return ErrInvalid
		}
		if d.IsDir() {
			return nil
		}
		f, e := os.Open(path)
		if e != nil {
			return e
		}
		e = f.Sync()
		f.Close()
		return e
	}); e != nil {
		return e
	}
	for _, c := range components {
		role := filepath.Join(stage, c.ID)
		for _, dir := range []string{"state", "files"} {
			path := filepath.Join(role, dir)
			if _, e := os.Stat(path); errors.Is(e, os.ErrNotExist) {
				continue
			}
			if e := filepath.WalkDir(path, func(p string, d os.DirEntry, e error) error {
				if e != nil {
					return e
				}
				if e = os.Chown(p, c.StateOwner.UID, c.StateOwner.GID); e != nil {
					return e
				}
				mode := os.FileMode(0600)
				if d.IsDir() {
					mode = 0700
				}
				return os.Chmod(p, mode)
			}); e != nil {
				return e
			}
		}
		path := filepath.Join(role, "config.json")
		if e := os.Chown(path, c.ConfigOwner.UID, c.ConfigOwner.GID); e != nil {
			return e
		}
		if e := os.Chmod(path, os.FileMode(c.ConfigMode)); e != nil {
			return e
		}
		if e := os.Chmod(role, 0755); e != nil {
			return e
		}
	}
	dirs := []string{}
	if e := filepath.WalkDir(stage, func(path string, d os.DirEntry, e error) error {
		if e != nil {
			return e
		}
		if d.IsDir() {
			dirs = append(dirs, path)
		}
		return nil
	}); e != nil {
		return e
	}
	sort.Slice(dirs, func(i, j int) bool { return len(dirs[i]) > len(dirs[j]) })
	for _, p := range dirs {
		if e := syncDir(p); e != nil {
			return e
		}
	}
	return os.Chmod(stage, 0755)
}

func readableBy(fileOwner Owner, mode uint32, service Owner) bool {
	if service.UID == 0 {
		return true
	}
	if fileOwner.UID == service.UID {
		return mode&0400 != 0
	}
	if fileOwner.GID == service.GID {
		return mode&0040 != 0
	}
	return mode&0004 != 0
}
func traversableTarget(target string, service Owner) bool {
	if service.UID == 0 {
		return true
	}
	for p := filepath.Dir(target); ; p = filepath.Dir(p) {
		st, e := os.Lstat(p)
		if e != nil || !st.IsDir() {
			return false
		}
		mode := uint32(st.Mode().Perm())
		o := owner(st)
		if o.UID == service.UID {
			if mode&0100 == 0 {
				return false
			}
		} else if o.GID == service.GID {
			if mode&0010 == 0 {
				return false
			}
		} else if mode&0001 == 0 {
			return false
		}
		if p == "/" {
			break
		}
	}
	return true
}
