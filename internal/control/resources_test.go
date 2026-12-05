package control

import (
	"encoding/json"
	"strings"
	"testing"
	"time"

	"github.com/nicccce/meshstrata/internal/domain"
)

func resourceFixture() ResourceSnapshot {
	now := time.Now()
	pct := 25.0
	cpus := 2
	total, avail, used := "18446744073709551615", "13835058055282163711", "4611686018427387904"
	cap := ResourceCapacity{ResourceStatus: ResourceStatus{State: "available"}, MeasuredAt: now, TotalBytes: &total, AvailableBytes: &avail, UsedBytes: &used, UsedPercent: &pct}
	return ResourceSnapshot{ResourceStatus: ResourceStatus{State: "available"}, Contract: ResourceContract, StartedAt: now.Add(-time.Second), FinishedAt: now,
		Interval: ResourceInterval{StartedAt: now.Add(-time.Second), EndedAt: now, ElapsedMS: 1000}, Scope: ResourceScope{"procfs_visible_all_cpus_not_cgroup_quota", "procfs_visible_system_not_process_rss", "filesystem_containing_agent_state_dir", "current_network_namespace_interfaces_not_subscription_usage"},
		CPU: ResourceCPU{ResourceStatus: ResourceStatus{State: "available"}, UsagePercent: &pct, LogicalCPUs: &cpus}, Memory: cap, Disk: cap, Network: ResourceNetwork{ResourceStatus: ResourceStatus{State: "available"}, Interfaces: []ResourceInterface{}}}
}
func TestResourcePrecisionStrictEnvelopeAndIdentity(t *testing.T) {
	node := domain.ID("node_" + strings.Repeat("a", 32))
	session, _ := domain.NewID("session")
	id, _ := domain.NewID("msg")
	qid, _ := domain.NewID("reswire")
	s := resourceFixture()
	if !s.Valid() {
		t.Fatal("valid snapshot refused")
	}
	v := ResourceMessage{Version: 1, Type: "resource_result", NodeID: node, SessionID: session, MessageID: id, SentAt: time.Now(), Result: &ResourceResult{ID: qid, Snapshot: &s}}
	raw, _ := json.Marshal(v)
	got, err := DecodeResource(raw, node)
	if err != nil || *got.Result.Snapshot.Memory.TotalBytes != "18446744073709551615" {
		t.Fatal("integer narrowed", err)
	}
	other := domain.ID("node_" + strings.Repeat("b", 32))
	if _, err = DecodeResource(raw, other); err == nil {
		t.Fatal("cross-node accepted")
	}
	for _, bad := range []string{strings.Replace(string(raw), `"version":1`, `"version":1,"version":1`, 1), strings.Replace(string(raw), `"version":1`, `"version":1,"unknown":true`, 1), strings.Replace(string(raw), `"18446744073709551615"`, `18446744073709551615`, 1), strings.Replace(string(raw), `"18446744073709551615"`, `"018446744073709551615"`, 1)} {
		if _, err := DecodeResource([]byte(bad), node); err == nil {
			t.Fatal("invalid envelope or precision accepted")
		}
	}
	legacy := Message{Version: 1, Type: "hello", NodeID: node, MessageID: id, SentAt: time.Now(), Hello: &Hello{NodeID: node, RevocationEpoch: 1, PendingResults: []Result{}}}
	raw, _ = json.Marshal(legacy)
	if _, err := Decode(raw, node); err != nil {
		t.Fatal("legacy hello changed", err)
	}
	if _, err := Decode([]byte(strings.Replace(string(raw), `"hello":`, `"resource":true,"hello":`, 1)), node); err == nil {
		t.Fatal("legacy decoder relaxed")
	}
}
func TestResourceValidationMissingAndBounds(t *testing.T) {
	for _, change := range []func(*ResourceSnapshot){
		func(s *ResourceSnapshot) { v := 101.0; s.CPU.UsagePercent = &v },
		func(s *ResourceSnapshot) { s.Interval.ElapsedMS = 0 },
		func(s *ResourceSnapshot) { s.Memory.State = "unavailable"; s.Memory.Reason = "missing" },
		func(s *ResourceSnapshot) { s.Scope.CPU = "process" },
		func(s *ResourceSnapshot) { s.Network.State = "partial" },
		func(s *ResourceSnapshot) { s.State = "unavailable"; s.Reason = "missing" },
	} {
		s := resourceFixture()
		change(&s)
		if s.Valid() {
			t.Fatal("invalid metric accepted")
		}
	}
	s := resourceFixture()
	s.State = "partial"
	s.CPU = ResourceCPU{ResourceStatus: ResourceStatus{State: "unavailable", Reason: "counter_reset"}}
	if !s.Valid() {
		t.Fatal("partial unknown must remain valid")
	}
}
