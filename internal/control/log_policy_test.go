package control

import (
	"encoding/json"
	"github.com/nicccce/meshstrata/internal/logging"
	"strings"
	"testing"
	"time"
)

func TestLogPolicyWireStrictAndCapability(t *testing.T) {
	node, session, id := usageID("node"), usageID("session"), usageID("request")
	deadline := time.Now().Add(time.Second)
	cmd := logging.ManagedPolicy{Authority: strings.Repeat("a", 26), Revision: 2, Policy: logging.Spec("warn", logging.DefaultPolicy())}
	msg := LogPolicyMessage{Type: "log_policy_query", NodeID: node, SessionID: session, RequestID: id, Deadline: &deadline, Desired: &cmd}
	raw, _ := json.Marshal(msg)
	if _, e := DecodeLogPolicy(raw, node, session); e != nil {
		t.Fatal(e)
	}
	for _, bad := range []string{strings.Replace(string(raw), `"type":"log_policy_query"`, `"type":"log_policy_query","path":"/tmp/other"`, 1), strings.Replace(string(raw), `"type":"log_policy_query"`, `"type":"log_policy_query","type":"log_policy_report"`, 1)} {
		if _, e := DecodeLogPolicy([]byte(bad), node, session); e == nil {
			t.Fatal("unknown/duplicate")
		}
	}
	if _, e := DecodeLogPolicy(raw, usageID("other"), session); e == nil {
		t.Fatal("cross node")
	}
	for _, offer := range []string{"meshstrata.control.v1" + ResourceSuffix + LogPolicySuffix, SubprotocolV2Setup + ResourceSuffix + LogTailSuffix + UsageSuffix + LogPolicySuffix} {
		_, resources, _, _, policy := LogPolicyBase(offer)
		if !resources || !policy {
			t.Fatal("capability")
		}
	}
	if _, _, _, _, policy := LogPolicyBase(SubprotocolV2 + LogPolicySuffix); policy {
		t.Fatal("missing session extension")
	}
}
