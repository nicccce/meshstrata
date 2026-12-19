package scripts

import (
	"bytes"
	"context"
	"encoding/json"
	"os/exec"
	"strings"
	"time"
)

const image = "docker.io/library/python:3.13-alpine"

// Only this fixed bootstrap is visible in OCI process arguments. Payload and
// per-job credentials arrive via stdin. The inner timeout survives a lost CLI.
const bootstrap = `import json, subprocess, sys
p = json.load(sys.stdin)
env = {"PATH":"/usr/local/bin:/usr/bin:/bin", "HOME":"/tmp", "LANG":"C.UTF-8",
       "MS_SECRET":p["secret"], "MS_TRIGGER":p["trigger"], "MS_NODE_ID":p["node_id"],
       "MS_QUOTA":p["quota"], "MS_RUN_ID":p["run_id"]}
argv = [sys.executable, "-I", "-B", "-u", "-"] if p["language"] == "python" else ["/bin/sh", "-s"]
try:
    code = subprocess.run(argv, input=p["source"].encode(), env=env, timeout=p["timeout"]).returncode
except subprocess.TimeoutExpired:
    sys.exit(124)
sys.exit(code if code >= 0 else 128-code)
`

type request struct {
	Source   string `json:"source"`
	Secret   string `json:"secret"`
	Language string `json:"language"`
	Trigger  string `json:"trigger"`
	NodeID   string `json:"node_id"`
	Quota    string `json:"quota"`
	RunID    string `json:"run_id"`
	Timeout  int64  `json:"timeout"`
	Network  bool   `json:"-"`
}

type result struct {
	state, stdout, stderr, issue string
	code                         *int64
	truncated                    bool
}

type runner func(context.Context, request) result

type limitedOutput struct {
	buf       bytes.Buffer
	limit     int
	truncated bool
}

func (w *limitedOutput) Write(b []byte) (int, error) {
	n := min(len(b), w.limit-w.buf.Len())
	w.truncated = w.truncated || n < len(b)
	_, _ = w.buf.Write(b[:n])
	return len(b), nil
}

func containerArgs(r request) []string {
	network := "none"
	if r.Network {
		network = "bridge"
	}
	return []string{"run", "--rm", "-i", "--pull=never", "--name=meshstrata-" + r.RunID,
		"--network=" + network, "--read-only", "--cap-drop=ALL", "--security-opt=no-new-privileges",
		"--user=65534:65534", "--pids-limit=32", "--memory=128m", "--cpus=0.5", "--log-driver=none",
		"--tmpfs=/tmp:rw,noexec,nosuid,nodev,size=16m,mode=1777", "--workdir=/tmp",
		"--entrypoint=/usr/local/bin/python3", image, "-I", "-B", "-c", bootstrap}
}

func containerRunner(runtime string) runner {
	return func(parent context.Context, r request) result {
		if runtime != "docker" && runtime != "podman" {
			return result{state: "failed", issue: "runtime"}
		}
		ctx, cancel := context.WithTimeout(parent, time.Duration(r.Timeout+10)*time.Second)
		defer cancel()
		payload, err := json.Marshal(r)
		if err != nil {
			return result{state: "failed", issue: "runtime"}
		}
		defer clear(payload)
		cmd := exec.CommandContext(ctx, runtime, containerArgs(r)...)
		cmd.Stdin = bytes.NewReader(payload)
		// Leave room to redact a credential spanning the display limit.
		encoded, _ := json.Marshal(r.Secret)
		extra := len(encoded) - 2
		clear(encoded)
		out, logs := &limitedOutput{limit: 8192 + extra}, &limitedOutput{limit: 4096 + extra}
		cmd.Stdout, cmd.Stderr = out, logs
		cmd.WaitDelay = 2 * time.Second
		err = cmd.Run()
		res := result{state: "success", stdout: out.buf.String(), stderr: logs.buf.String(), truncated: out.truncated || logs.truncated}
		if ctx.Err() != nil {
			cleanup, stop := context.WithTimeout(context.Background(), 5*time.Second)
			defer stop()
			_ = exec.CommandContext(cleanup, runtime, "rm", "-f", "meshstrata-"+r.RunID).Run()
			res.state = "timeout"
		} else if cmd.ProcessState == nil {
			res.state, res.issue = "failed", "runtime"
		} else {
			code := int64(cmd.ProcessState.ExitCode())
			res.code = &code
			if err != nil {
				res.state = "failed"
				if code == 124 {
					res.state = "timeout"
				}
				if code == 125 || code == 126 || code == 127 {
					res.issue = "runtime"
				}
			}
		}
		return res
	}
}

func cleanOutput(raw, secret string, limit int) (string, bool) {
	if secret != "" {
		raw = strings.ReplaceAll(raw, secret, "[REDACTED]")
		encoded, _ := json.Marshal(secret)
		raw = strings.ReplaceAll(raw, string(encoded[1:len(encoded)-1]), "[REDACTED]")
	}
	truncated := len(raw) > limit
	return strings.ToValidUTF8(raw[:min(limit, len(raw))], "?"), truncated
}
