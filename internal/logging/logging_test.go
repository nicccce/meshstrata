package logging

import (
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"log/slog"
	"strings"
	"syscall"
	"testing"

	"github.com/nicccce/meshstrata/internal/domain"
)

func TestSafeDiagnosticsAndLevels(t *testing.T) {
	var out bytes.Buffer
	logger := New(&out, "warn")
	secret := "secret-password-in-never-log"
	token := strings.Repeat("x", 43)
	url := "https://panel.invalid/subscriptions/v1/config/" + token
	logger.Info("Publication accepted", "token", token)
	logger.With("password", secret).WithGroup(secret).Warn("Observation failed", "node", domain.ID("node_"+strings.Repeat("1", 32)), "code", domain.ErrorCode("TASK_EXPIRED"), "token", token, "download_url", url, "private_key", "-----BEGIN PRIVATE KEY-----", "error", fmt.Errorf("response %s password %s: %w", url, secret, syscall.ENOSPC), "data", map[string]string{"secret": secret})
	logger.Error("http: panic serving 127.0.0.1 " + url + secret)
	logger.Error(secret, "error", errors.New(secret))
	raw := out.String()
	for _, bad := range []string{secret, token, url, "PRIVATE KEY", "Publication accepted"} {
		if strings.Contains(raw, bad) {
			t.Fatalf("secret or filtered level in output: %q", bad)
		}
	}
	lines := strings.Split(strings.TrimSpace(raw), "\n")
	if len(lines) != 3 {
		t.Fatal(raw)
	}
	var decoded map[string]any
	if err := json.Unmarshal([]byte(lines[0]), &decoded); err != nil {
		t.Fatal(err)
	}
	if decoded["msg"] != "Observation failed" || decoded["code"] != "TASK_EXPIRED" || decoded["error"] != "NO_SPACE" || decoded["node"] == nil {
		t.Fatal(decoded)
	}
	if !strings.Contains(raw, "HTTP handler panic") || !strings.Contains(raw, "Runtime diagnostic") {
		t.Fatal("unstructured diagnostics lost entirely")
	}
}
func TestDefaultGlobalLoggerUsesSameSafeSink(t *testing.T) {
	w, err := Open(privateState(t), "controller", DefaultPolicy())
	if err != nil {
		t.Fatal(err)
	}
	defer w.Close()
	previous := slog.Default()
	slog.SetDefault(New(w, "error"))
	defer slog.SetDefault(previous)
	slog.Warn("Observation failed", "code", "TASK_EXPIRED")
	_, total := checkedFiles(t, w)
	if total != 0 {
		t.Fatal("global logger bypassed configured level")
	}
	slog.Error("Observation failed", "code", "TASK_EXPIRED")
	files, total := checkedFiles(t, w)
	if len(files) != 1 || total == 0 {
		t.Fatal("global logger bypassed bounded sink")
	}
	if status := StatusOf(slog.Default()); status == nil || status.State != "ready" {
		t.Fatal(status)
	}
}

func TestExistingSetupErrorCodes(t *testing.T) {
	for _, code := range []string{"LOCAL_POLICY_DENIED", "SETUP_LOCAL_MISMATCH", "SETUP_PLAN_STALE", "SETUP_UNSUPPORTED", "SETUP_UNAVAILABLE"} {
		var out bytes.Buffer
		New(&out, "warn").Error("Local action failed", "error", errors.New(code))
		var result map[string]any
		if err := json.Unmarshal(out.Bytes(), &result); err != nil {
			t.Fatal(err)
		}
		if result["error"] != code {
			t.Fatal("existing setup CLI contract lost", result)
		}
	}
}
