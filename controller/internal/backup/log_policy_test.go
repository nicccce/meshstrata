package backup

import (
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	agentbackup "github.com/nicccce/meshstrata/agent/backup"
	"github.com/nicccce/meshstrata/internal/logging"
)

func TestReleaseSchemaProfilesAreExact(t *testing.T) {
	inventory := map[string]string{}
	for n := 1; n <= 16; n++ {
		name := fmt.Sprintf("%03d_existing.sql", n)
		if n >= 13 && n <= 15 {
			name = []string{"013_b13_node_metadata.sql", "014_b13_location.sql", "015_b16_log_policy.sql"}[n-13]
		}
		inventory["controller/internal/storage/migrations/"+name] = strings.Repeat("a", 64)
		got, err := releaseSchema(inventory)
		if n == 12 || n == 15 {
			if err != nil || got != n {
				t.Fatalf("schema%d: %v", n, err)
			}
		} else if !errors.Is(err, ErrVersion) {
			t.Fatalf("unsupported schema%d accepted", n)
		}
	}
	delete(inventory, "controller/internal/storage/migrations/016_existing.sql")
	delete(inventory, "controller/internal/storage/migrations/014_b13_location.sql")
	if _, err := releaseSchema(inventory); !errors.Is(err, ErrVersion) {
		t.Fatal("gapped schema accepted")
	}
	inventory["controller/internal/storage/migrations/014_other.sql"] = strings.Repeat("a", 64)
	if _, err := releaseSchema(inventory); !errors.Is(err, ErrVersion) {
		t.Fatal("unknown schema15 migration admitted")
	}
}

func recoveryPolicy(t *testing.T, state string) []byte {
	t.Helper()
	w, err := logging.Open(state, "agent", logging.DefaultPolicy())
	if err != nil {
		t.Fatal(err)
	}
	m, err := logging.NewManager(w, "warn")
	if err != nil {
		t.Fatal(err)
	}
	if _, err = m.Apply(logging.ManagedPolicy{Authority: "test_authority_123456", Revision: 17, Policy: logging.Spec("info", logging.DefaultPolicy())}); err != nil {
		t.Fatal(err)
	}
	w.Close()
	raw, err := agentbackup.ReadLogPolicy(state)
	if err != nil {
		t.Fatal(err)
	}
	return raw
}

func TestCollectOnlyManagedControlState(t *testing.T) {
	state := t.TempDir()
	os.Chmod(state, 0700)
	raw := recoveryPolicy(t, state)
	os.WriteFile(filepath.Join(state, "logs/private-output"), []byte("do not collect"), 0600)
	os.WriteFile(filepath.Join(state, "logs/.managed-policy.json.tmp"), []byte("do not collect"), 0600)
	b := bundle{Manifest: Manifest{ReleaseSchema: 15, Components: []Component{{ID: "agent-000", Role: "agent", SourceState: state, ConfigMode: 0600}}}, Files: map[string][]byte{}}
	if err := collectLogPolicy(&b, 0, 15); err != nil {
		t.Fatal(err)
	}
	if err := collectState(&b, b.Manifest.Components[0]); err != nil {
		t.Fatal(err)
	}
	name := "agent-000/state/" + agentbackup.ManagedLogPolicy
	if len(b.Files) != 1 || !bytes.Equal(b.Files[name], raw) || !layoutValid(b) {
		t.Fatal("collected stream/lock/temp or changed control record", b.Manifest)
	}
	if err := collectLogPolicy(&b, 0, 12); !errors.Is(err, ErrVersion) {
		t.Fatal("legacy profile silently dropped management state")
	}
	for _, extra := range []string{"agent-000/state/logs/agent.1.log", "agent-000/state/logs/.agent.lock", "agent-000/state/logs/.managed-policy.json.tmp"} {
		b.Files[extra] = []byte("forbidden")
		if layoutValid(b) {
			t.Fatal("archive admits non-control log entry", extra)
		}
		delete(b.Files, extra)
	}
}

func TestPolicyPresenceAndControllerAuthority(t *testing.T) {
	root := t.TempDir()
	state := filepath.Join(root, "controller/state")
	os.MkdirAll(state, 0700)
	raw := recoveryPolicy(t, state)
	m := Manifest{ReleaseSchema: 15, Components: []Component{{ID: "controller", Role: "controller", LogPolicy: &LogPolicyPresence{Present: true, SHA256: hash(raw)}}}}
	if err := validateLogPolicies(root, m, 15, "test_authority_123456"); err != nil {
		t.Fatal(err)
	}
	if err := validateLogPolicies(root, m, 15, "another_authority_1234"); !errors.Is(err, ErrInvalid) {
		t.Fatal("Controller policy authority not bound to instance")
	}
	if err := validateLogPolicies(root, m, 12, "test_authority_123456"); !errors.Is(err, ErrVersion) {
		t.Fatal("new archive accepted as legacy")
	}
	os.Remove(filepath.Join(state, agentbackup.ManagedLogPolicy))
	if err := validateLogPolicies(root, m, 15, "test_authority_123456"); !errors.Is(err, ErrInvalid) {
		t.Fatal("missing snapshotted record accepted")
	}
	m.Components[0].LogPolicy = nil
	if err := validateLogPolicies(root, m, 15, "test_authority_123456"); !errors.Is(err, ErrInvalid) {
		t.Fatal("schema15 missing explicit presence marker accepted")
	}
	m.Components[0].LogPolicy = &LogPolicyPresence{}
	if err := validateLogPolicies(root, m, 15, "test_authority_123456"); err != nil {
		t.Fatal("startup baseline rejected", err)
	}
}

func TestSchema15PresenceMetadataIsExplicit(t *testing.T) {
	for _, raw := range []string{`{}`, `{"present":null}`, `{"present":true}`, `{"present":false,"sha256":"unexpected"}`, `{"present":false,"present":true}`} {
		var presence LogPolicyPresence
		if err := strict([]byte(raw), &presence); err == nil {
			t.Fatal("ambiguous policy presence accepted", raw)
		}
	}
	for _, raw := range []string{`{"present":false}`, `{"present":true,"sha256":"` + strings.Repeat("a", 64) + `"}`} {
		var presence LogPolicyPresence
		if err := strict([]byte(raw), &presence); err != nil {
			t.Fatal(err)
		}
	}
}

func TestSameBootActiveRestoreKeepsOriginalLeaseDeadline(t *testing.T) {
	source := t.TempDir()
	os.Chmod(source, 0700)
	w, err := logging.Open(source, "agent", logging.DefaultPolicy())
	if err != nil {
		t.Fatal(err)
	}
	m, err := logging.NewManager(w, "warn")
	if err != nil {
		t.Fatal(err)
	}
	until := time.Now().Add(30 * time.Minute).UTC()
	command := logging.ManagedPolicy{Authority: "test_authority_123456", Revision: 19, Policy: logging.Spec("info", logging.DefaultPolicy()), DebugUntil: &until}
	if _, err := m.Apply(command); err != nil {
		t.Fatal(err)
	}
	w.Close()
	raw, err := agentbackup.ReadLogPolicy(source)
	if err != nil {
		t.Fatal(err)
	}
	destination := t.TempDir()
	os.Chmod(destination, 0700)
	os.Mkdir(filepath.Join(destination, "logs"), 0700)
	os.WriteFile(filepath.Join(destination, agentbackup.ManagedLogPolicy), raw, 0600)
	w, err = logging.Open(destination, "agent", logging.DefaultPolicy())
	if err != nil {
		t.Fatal(err)
	}
	defer w.Close()
	m, err = logging.NewManager(w, "error")
	if err != nil {
		t.Fatal(err)
	}
	if got, err := m.Apply(command); err != nil || got.DebugState != "active" || !got.DebugUntil.Equal(until) {
		t.Fatal("same-boot original lease was changed", got, err)
	}
	after, err := agentbackup.ReadLogPolicy(destination)
	if err != nil || !bytes.Equal(raw, after) {
		t.Fatal("restore or identical replay recomputed boot deadline", err)
	}
}

func TestRestoredPolicyCannotReopenDebugOrLoseHighWater(t *testing.T) {
	for _, mode := range []string{"cross_boot", "utc_expired", "boot_expired", "consumed"} {
		t.Run(mode, func(t *testing.T) {
			source := t.TempDir()
			os.Chmod(source, 0700)
			raw := recoveryPolicy(t, source)
			state, err := agentbackup.DecodeLogPolicy(raw)
			if err != nil {
				t.Fatal(err)
			}
			until := time.Now().Add(30 * time.Minute).UTC()
			state.Command.DebugUntil = &until
			state.DeadlineBoot = 1 << 62
			switch mode {
			case "cross_boot":
				state.BootID = "00000000-0000-0000-0000-000000000000"
			case "utc_expired":
				until = time.Now().Add(-time.Hour).UTC()
			case "boot_expired":
				state.DeadlineBoot = 1
			case "consumed":
				state.Consumed = true
			}
			raw, _ = json.Marshal(state)
			// This is the exact file-only staging used by recovery, with no
			// logging Manager invoked on the source or validation scratch.
			destination := t.TempDir()
			os.Chmod(destination, 0700)
			os.Mkdir(filepath.Join(destination, "logs"), 0700)
			os.WriteFile(filepath.Join(destination, agentbackup.ManagedLogPolicy), raw, 0600)
			w, err := logging.Open(destination, "agent", logging.DefaultPolicy())
			if err != nil {
				t.Fatal(err)
			}
			m, err := logging.NewManager(w, "error")
			if err != nil {
				t.Fatal(err)
			}
			report := m.Report()
			if report.EffectiveLevel != "info" || report.DebugState == "active" || report.Revision != 17 || report.Authority != state.Command.Authority {
				t.Fatal("restored lease reopened or generation lost", report)
			}
			if _, err = m.Apply(state.Command); err != nil || m.Report().DebugState == "active" {
				t.Fatal("identical replay reopened restored lease", err)
			}
			old := state.Command
			old.Revision--
			if _, err = m.Apply(old); !errors.Is(err, logging.ErrPolicyConflict) {
				t.Fatal("restored high water rolled back", err)
			}
			old = state.Command
			old.Authority = "other_authority_12345"
			if _, err = m.Apply(old); !errors.Is(err, logging.ErrPolicyConflict) {
				t.Fatal("restored authority changed", err)
			}
			w.Close()
			persisted, err := agentbackup.ReadLogPolicy(destination)
			if err != nil {
				t.Fatal(err)
			}
			record, _ := agentbackup.DecodeLogPolicy(persisted)
			if !record.Consumed || !record.Command.Equal(state.Command) {
				t.Fatal("runtime did not durably consume restored original lease")
			}
		})
	}
}
