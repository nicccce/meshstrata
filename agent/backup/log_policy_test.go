package backup

import (
	"bytes"
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"testing"
	"time"

	"github.com/nicccce/meshstrata/internal/logging"
	"golang.org/x/sys/unix"
)

func policyFixture(t *testing.T) []byte {
	t.Helper()
	state := LogPolicyState{Command: logging.ManagedPolicy{Authority: "test_authority_123456", Revision: 7, Policy: logging.Spec("warn", logging.DefaultPolicy())}, BootID: "00000000-0000-0000-0000-000000000001"}
	raw, err := json.Marshal(state)
	if err != nil {
		t.Fatal(err)
	}
	return raw
}

func TestPolicyRecoveryStrictFormat(t *testing.T) {
	raw := policyFixture(t)
	for _, mutate := range []func([]byte) []byte{
		func(b []byte) []byte { return bytes.Replace(b, []byte(`"consumed":false,`), nil, 1) },
		func(b []byte) []byte {
			return bytes.Replace(b, []byte(`"consumed":false`), []byte(`"consumed":null`), 1)
		},
		func(b []byte) []byte {
			return bytes.Replace(b, []byte(`"revision":7`), []byte(`"revision":7,"revision":8`), 1)
		},
		func(b []byte) []byte {
			return bytes.Replace(b, []byte(`"deadline_boot_ns":0`), []byte(`"deadline_boot_ns":-1`), 1)
		},
		func(b []byte) []byte {
			return bytes.Replace(b, []byte(`"restart_ended":false`), []byte(`"restart_ended":true`), 1)
		},
		func(b []byte) []byte { return append(b, []byte(`{}`)...) },
	} {
		if _, err := DecodeLogPolicy(mutate(bytes.Clone(raw))); !errors.Is(err, ErrInvalid) {
			t.Fatal("malformed control record accepted", err)
		}
	}
	state, err := DecodeLogPolicy(raw)
	if err != nil || state.Command.Revision != 7 {
		t.Fatal(err)
	}
	until := time.Now().Add(-time.Hour).UTC()
	state.Command.DebugUntil, state.Consumed = &until, true
	state.RestartEnded = true
	consumed, _ := json.Marshal(state)
	if got, err := DecodeLogPolicy(consumed); err != nil || !got.Consumed || !got.RestartEnded || got.Command.Authority != state.Command.Authority {
		t.Fatal("consumed generation lost", err)
	}
}

func TestPolicyRecoveryReadsOnlyControlFileAndRefusesLinks(t *testing.T) {
	root := t.TempDir()
	os.Chmod(root, 0700)
	if got, err := ReadLogPolicy(root); err != nil || got != nil {
		t.Fatal("missing policy is not startup baseline", err)
	}
	logs := filepath.Join(root, "logs")
	os.Mkdir(logs, 0700)
	path := filepath.Join(root, ManagedLogPolicy)
	raw := policyFixture(t)
	os.WriteFile(path, raw, 0600)
	// Neither a stream nor an unknown temporary file is part of recovery input.
	os.WriteFile(filepath.Join(logs, "agent.0000000000000000001.log"), []byte("private output"), 0600)
	os.WriteFile(filepath.Join(logs, ".managed-policy.json.tmp"), []byte("invalid temporary record"), 0600)
	if got, err := ReadLogPolicy(root); err != nil || !bytes.Equal(got, raw) {
		t.Fatal("control bytes changed", err)
	}
	os.Chmod(path, 0644)
	if _, err := ReadLogPolicy(root); !errors.Is(err, ErrInvalid) {
		t.Fatal("public policy accepted", err)
	}
	os.Chmod(path, 0600)
	os.Link(path, filepath.Join(root, "alias"))
	if _, err := ReadLogPolicy(root); !errors.Is(err, ErrInvalid) {
		t.Fatal("hardlinked policy accepted", err)
	}
	os.Remove(filepath.Join(root, "alias"))
	os.Rename(path, filepath.Join(root, "outside"))
	os.Symlink("../outside", path)
	if _, err := ReadLogPolicy(root); !errors.Is(err, ErrInvalid) {
		t.Fatal("symlinked policy accepted", err)
	}
	os.Remove(path)
	if err := unix.Mkfifo(path, 0600); err != nil {
		t.Fatal(err)
	}
	if _, err := ReadLogPolicy(root); !errors.Is(err, ErrInvalid) {
		t.Fatal("FIFO control record accepted", err)
	}
}
