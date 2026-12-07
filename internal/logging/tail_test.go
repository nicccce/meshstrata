package logging

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func TestTailAcrossRotationsAndComponentScope(t *testing.T) {
	state := privateState(t)
	policy := Policy{FileBytes: 160, Files: 8, TotalBytes: 1280, Retention: time.Hour}
	writer, err := Open(state, "agent", policy)
	if err != nil {
		t.Fatal(err)
	}
	defer writer.Close()
	logger := New(writer, "debug").With("component", "agent")
	result, err := TailOf(t.Context(), logger, 2, MaxTailBytes)
	if err != nil || result.Records == nil || len(result.Records) != 0 || result.Truncated {
		t.Fatalf("empty tail = %+v %v", result, err)
	}
	controller, err := Open(state, "controller", policy)
	if err != nil {
		t.Fatal(err)
	}
	defer controller.Close()
	New(controller, "info").Warn("Controller stopped")
	for _, code := range []string{"FIRST", "SECOND", "THIRD"} {
		logger.Warn("Agent started", "code", code, "token", "should-never-appear")
	}
	if files, _ := checkedFiles(t, writer); len(files) < 2 {
		t.Fatal("rotation must have occurred")
	}
	result, err = TailOf(t.Context(), logger, 2, MaxTailBytes)
	if err != nil || len(result.Records) != 2 || result.Records[0].Code != "SECOND" || result.Records[1].Code != "THIRD" || !result.Truncated {
		t.Fatalf("cross-file tail = %+v %v", result, err)
	}
	result, err = writer.Tail(t.Context(), MaxTailLines, MaxTailBytes)
	if err != nil || len(result.Records) != 3 || result.Truncated || result.Skipped != 0 {
		t.Fatalf("full tail = %+v %v", result, err)
	}
	for _, record := range result.Records {
		if record.Message != "Agent started" || record.Level != "WARN" || record.Time.IsZero() {
			t.Fatalf("unexpected record: %+v", record)
		}
	}
}

const knownRecord = `{"time":"2026-12-07T00:00:00Z","level":"WARN","msg":"Agent stopped"}`

func TestTailByteBoundaryAndFiltering(t *testing.T) {
	writer, err := Open(privateState(t), "agent", DefaultPolicy())
	if err != nil {
		t.Fatal(err)
	}
	defer writer.Close()
	for _, line := range []string{knownRecord, knownRecord} {
		if _, err := writer.Write([]byte(line + "\n")); err != nil {
			t.Fatal(err)
		}
	}
	for _, tc := range []struct {
		budget, want int
		truncated    bool
	}{
		{1, 0, true},
		{len(knownRecord), 0, true},
		{len(knownRecord) + 1, 1, true},
		{2*(len(knownRecord)+1) - 1, 1, true},
		{2 * (len(knownRecord) + 1), 2, false},
	} {
		got, err := writer.Tail(t.Context(), MaxTailLines, tc.budget)
		if err != nil || len(got.Records) != tc.want || got.Truncated != tc.truncated {
			t.Fatalf("budget %d: %+v %v", tc.budget, got, err)
		}
	}
	lines := `broken secret
{"time":"2026-12-07T00:00:00Z","level":"ERROR","msg":"secret.url","stage":"/secret","error":"private detail","node":"secret","code":"LOG_NO_SPACE","token":"secret"}
{"broken":"secret"}`
	if _, err := writer.Write([]byte(lines)); err != nil {
		t.Fatal(err)
	}
	got, err := writer.Tail(t.Context(), MaxTailLines, MaxTailBytes)
	if err != nil || len(got.Records) != 3 || got.Truncated || got.Skipped != 2 {
		t.Fatalf("filter = %+v %v", got, err)
	}
	serialized, err := json.Marshal(got)
	if err != nil || bytes.Contains(serialized, []byte("secret")) || !bytes.Contains(serialized, []byte("Runtime diagnostic")) || got.Records[2].Code != "LOG_NO_SPACE" {
		t.Fatalf("filtered record = %s %v", serialized, err)
	}
}

func TestTailRefusesLinksAndClosedSource(t *testing.T) {
	for _, create := range []struct {
		name string
		link func(string, string) error
	}{
		{"symlink", os.Symlink}, {"hardlink", os.Link},
	} {
		t.Run(create.name, func(t *testing.T) {
			state := privateState(t)
			writer, err := Open(state, "agent", DefaultPolicy())
			if err != nil {
				t.Fatal(err)
			}
			defer writer.Close()
			secret := filepath.Join(t.TempDir(), "other")
			if err := os.WriteFile(secret, []byte(knownRecord+"\n"), 0600); err != nil {
				t.Fatal(err)
			}
			name := fmt.Sprintf("agent.%019d.log", time.Now().UnixNano())
			if err := create.link(secret, filepath.Join(state, "logs", name)); err != nil {
				t.Fatal(err)
			}
			if got, err := writer.Tail(t.Context(), 1, MaxTailBytes); !errors.Is(err, ErrUnsafe) || len(got.Records) != 0 {
				t.Fatalf("unsafe source = %+v %v", got, err)
			}
		})
	}
	now := time.Now()
	writer, err := open(privateState(t), "agent", DefaultPolicy(), func() time.Time { return now })
	if err != nil {
		t.Fatal(err)
	}
	if _, err = writer.Write([]byte(knownRecord + "\n")); err != nil {
		t.Fatal(err)
	}
	now = now.Add(DefaultPolicy().Retention)
	got, err := writer.Tail(t.Context(), 2, MaxTailBytes)
	if err != nil || len(got.Records) != 0 {
		t.Fatalf("expired = %+v %v", got, err)
	}
	cancelled, cancel := context.WithCancel(t.Context())
	cancel()
	if _, err := writer.Tail(cancelled, 1, MaxTailBytes); !errors.Is(err, context.Canceled) {
		t.Fatal(err)
	}
	writer.mu.Lock()
	waiting, stop := context.WithTimeout(t.Context(), 10*time.Millisecond)
	_, err = writer.Tail(waiting, 1, MaxTailBytes)
	writer.mu.Unlock()
	stop()
	if !errors.Is(err, context.DeadlineExceeded) {
		t.Fatalf("while locked = %v", err)
	}
	for _, limits := range [][2]int{{0, 1}, {MaxTailLines + 1, 1}, {1, 0}, {1, MaxTailBytes + 1}} {
		if _, err := writer.Tail(t.Context(), limits[0], limits[1]); !errors.Is(err, ErrTailLimits) {
			t.Fatal(err)
		}
	}
	writer.Close()
	if _, err := writer.Tail(t.Context(), 1, 1); !errors.Is(err, os.ErrClosed) {
		t.Fatal(err)
	}
	if _, err := TailOf(t.Context(), New(&strings.Builder{}, "info"), 1, 1); !errors.Is(err, ErrTailUnavailable) {
		t.Fatal(err)
	}
}
