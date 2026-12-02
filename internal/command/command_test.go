package command

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"github.com/nicccce/meshstrata/internal/domain"
	"github.com/nicccce/meshstrata/internal/logging"
	"log/slog"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/nicccce/meshstrata/internal/config"
)

func testApp(name string) Component[config.Agent] {
	return Component[config.Agent]{Name: name, Load: config.LoadAgent}
}

func TestCommands(t *testing.T) {
	for _, component := range []string{"controller", "agent"} {
		for _, tc := range []struct {
			name string
			args []string
			code int
		}{
			{"version", []string{"version"}, 0},
			{"config", []string{"check-config"}, 0},
			{"help", []string{"-h"}, 0},
			{"unknown", []string{"no-such-command"}, 2},
			{"extra", []string{"version", "extra"}, 2},
			{"bad_file", []string{"check-config", "-config", filepath.Join(t.TempDir(), "missing")}, 2},
		} {
			t.Run(component+"/"+tc.name, func(t *testing.T) {
				var out, stderr bytes.Buffer
				if code := Execute(testApp(component), tc.args, &out, &stderr); code != tc.code {
					t.Fatalf("exit %d, want %d: %s", code, tc.code, stderr.String())
				}
				if tc.name == "version" || tc.name == "config" {
					var result map[string]any
					if err := json.Unmarshal(out.Bytes(), &result); err != nil {
						t.Fatal(err)
					}
					if result["component"] != component {
						t.Fatalf("unexpected output: %s", out.String())
					}
				}
			})
		}
	}
}

func TestCheckConfigDoesNotCreateState(t *testing.T) {
	dir := t.TempDir()
	state := filepath.Join(dir, "absent")
	path := filepath.Join(dir, "config.json")
	body, _ := json.Marshal(map[string]string{"state_dir": state})
	if err := os.WriteFile(path, body, 0o600); err != nil {
		t.Fatal(err)
	}
	var output bytes.Buffer
	if code := Execute(testApp("agent"), []string{"check-config", "-config", path}, &output, &output); code != 0 {
		t.Fatal(output.String())
	}
	if _, err := os.Stat(state); !os.IsNotExist(err) {
		t.Fatal("check-config created state")
	}
}

func TestRunLogging(t *testing.T) {
	state := filepath.Join(t.TempDir(), "state")
	path := filepath.Join(t.TempDir(), "config.json")
	os.WriteFile(path, []byte(`{"state_dir":"`+state+`","log_level":"error"}`), 0600)
	if _, err := config.LoadAgent(path); err != nil {
		t.Fatal(err)
	}
	secret := "dont-log-password-or-https://panel.invalid/subscriptions/v1/config/" + strings.Repeat("x", 43)
	app := testApp("agent")
	app.Run = func(ctx context.Context, cfg config.Agent, logger *slog.Logger) error {
		slog.Warn("Observation unavailable", "code", "OBSERVATION_UNAVAILABLE")
		logger.Error("Observation failed", "node", domain.ID("node_"+strings.Repeat("1", 32)), "code", "TASK_EXPIRED", "password", secret)
		if status := logging.StatusOf(slog.Default()); status == nil || status.State != "ready" {
			t.Fatal(status)
		}
		return errors.New(secret)
	}
	var out, stderr bytes.Buffer
	if code := Execute(app, []string{"run", "-config", path}, &out, &stderr); code != 1 {
		t.Fatal(code, stderr.String())
	}
	files, err := filepath.Glob(filepath.Join(state, "logs", "agent.*.log"))
	if err != nil || len(files) != 1 {
		t.Fatal(files, err)
	}
	raw, err := os.ReadFile(files[0])
	if err != nil {
		t.Fatal(err)
	}
	if strings.Contains(string(raw), secret) || strings.Contains(string(raw), "Observation unavailable") || strings.Contains(stderr.String(), secret) {
		t.Fatal("unsafe or filtered record written")
	}
	if !strings.Contains(string(raw), "TASK_EXPIRED") || !strings.Contains(string(raw), "Component failed") {
		t.Fatal(string(raw))
	}
	if stderr.Len() != 0 || out.Len() != 0 {
		t.Fatal("runtime logs duplicated to stdout/stderr")
	}
}

func TestCLIFlagErrorNeverEchoesSecret(t *testing.T) {
	var out, stderr bytes.Buffer
	secret := "never_echo_unknown_password_flag"
	if code := Execute(testApp("agent"), []string{"run", "--" + secret}, &out, &stderr); code != 2 {
		t.Fatal(code)
	}
	if strings.Contains(stderr.String(), secret) {
		t.Fatal("flag value leaked")
	}
}
