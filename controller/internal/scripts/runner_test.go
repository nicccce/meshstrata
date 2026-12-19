package scripts

import (
	"context"
	"crypto/rand"
	"os"
	"testing"
)

func TestScriptContainerIntegration(t *testing.T) {
	runtime := os.Getenv("MESHSTRATA_SCRIPT_TEST_RUNTIME")
	if runtime == "" {
		t.Skip("set MESHSTRATA_SCRIPT_TEST_RUNTIME to docker or podman with the runtime image already present")
	}
	for _, tc := range []struct{ name, language, source, state, out, log string }{
		{"python", "python", `import json, os, sys
assert os.getuid() == 65534
assert os.environ["MS_SECRET"] == "demo-value"
assert json.loads(os.environ["MS_QUOTA"])["used_bytes"] == "42"
print("sample", file=sys.stderr)
print('{"summary":"用量"}')`, "success", "{\"summary\":\"用量\"}\n", "sample\n"},
		{"shell", "shell", `echo "$MS_TRIGGER:$MS_NODE_ID"
echo 'log' >&2`, "success", "manual:test-node\n", "log\n"},
		{"timeout", "python", "import time; time.sleep(5)", "timeout", "", ""},
	} {
		t.Run(tc.name, func(t *testing.T) {
			r := request{Source: tc.source, Language: tc.language, RunID: "run_" + rand.Text(), Trigger: "manual", NodeID: "test-node", Quota: `{"used_bytes":"42"}`, Secret: "demo-value", Timeout: 1}
			got := containerRunner(runtime)(context.Background(), r)
			if got.state != tc.state || got.stdout != tc.out || got.stderr != tc.log || got.issue != "" || got.truncated {
				t.Fatalf("state=%s issue=%s stdout=%q stderr=%q", got.state, got.issue, got.stdout, got.stderr)
			}
		})
	}
}
