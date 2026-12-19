package agent

import (
	"context"
	"encoding/json"
	"net/netip"
	"os"
	"path/filepath"
	"reflect"
	"testing"
	"time"

	"github.com/nicccce/meshstrata/internal/config"
	"github.com/nicccce/meshstrata/internal/control"
	"github.com/nicccce/meshstrata/internal/domain"
)

func TestSetupMaterialDurableImmutablePermissionsAndOutbox(t *testing.T) {
	root := t.TempDir()
	if e := os.Chmod(root, 0700); e != nil {
		t.Fatal(e)
	}
	cfg := config.Agent{Common: config.Common{StateDir: root}, Control: &config.AgentControl{NodeID: "node_11111111111111111111111111111111"}, Runtime: &config.AgentRuntime{Setup: &config.SetupPolicy{Material: control.LocalMaterial{ID: "material_11111111111111111111111111111111", Purpose: "reality_private_key"}}}}
	d, e := setupDir(cfg)
	if e != nil {
		t.Fatal(e)
	}
	m, e := loadSetupMaterial(cfg, d)
	if e != nil {
		t.Fatal(e)
	}
	d.Close()
	d, e = setupDir(cfg)
	if e != nil {
		t.Fatal(e)
	}
	defer d.Close()
	again, e := loadSetupMaterial(cfg, d)
	if e != nil || !reflect.DeepEqual(m, again) {
		t.Fatal("restart changed material", e)
	}
	for path, mode := range map[string]os.FileMode{"setup": 0700, "setup/material.json": 0600} {
		info, e := os.Stat(filepath.Join(root, path))
		if e != nil || info.Mode().Perm() != mode {
			t.Fatal("permissions", e)
		}
	}
	changed := cfg
	runtime := *cfg.Runtime
	policy := *runtime.Setup
	policy.Material.ID = "material_22222222222222222222222222222222"
	runtime.Setup = &policy
	changed.Runtime = &runtime
	if _, e = loadSetupMaterial(changed, d); e == nil {
		t.Fatal("material mismatch accepted")
	}
	choices := control.SetupChoices{Protocol: domain.VLESS, ListenAddress: "127.0.0.1", PoolFirst: 19000, PoolLast: 19002, AdvertiseHost: "127.0.0.1", RealityDestination: "127.0.0.1:19443", ServerNames: []string{"test.local"}, DNS: control.SetupDNS{Bootstrap: []string{"127.0.0.1"}, Resolvers: []string{"127.0.0.1"}}, Canary: control.SetupCanary{Host: "127.0.0.1", Port: 19444}, AllowedNextNodes: []domain.ID{}}
	digest, _ := control.ComponentDigest(choices)
	plan := control.SetupPlan{Contract: control.SetupContract, NodeID: domain.ID(cfg.Control.NodeID), NodeRevision: 1, Plan: control.Pin{ID: "setup_11111111111111111111111111111111", Revision: 1, Digest: digest}, ExpiresAt: time.Now().UTC().Add(time.Minute), Choices: choices}
	dns, socks, ep, e := control.SetupCandidate(plan, m.Reality)
	if e != nil {
		t.Fatal(e)
	}
	report := control.SetupReport{Contract: control.SetupContract, Plan: plan.Plan, Report: control.Pin{ID: "report_11111111111111111111111111111111", Revision: 1}, NodeRevision: 1, ApprovedChoicesDigest: digest, Reality: m.Reality, EndpointPublic: ep, ApprovedDNS: dns, ApprovedSockets: socks, TopologyDigest: digest, Canary: choices.Canary, CreatedAt: time.Now().UTC()}
	report.Report.Digest, _ = report.Digest()
	if !report.Matches(plan) {
		t.Fatal("bad report")
	}
	raw, _ := json.Marshal(setupCheckpoint{Plan: plan, Report: report})
	if _, e = d.Replace("outbox.json", raw); e != nil {
		t.Fatal(e)
	}
	box, e := openSetupOutbox(cfg)
	if e != nil {
		t.Fatal(e)
	}
	r, e := box.PendingSetup(context.Background())
	if e != nil || !reflect.DeepEqual(*r, report) {
		t.Fatal("outbox restart lost report", e)
	}
	receipt := control.SetupReceipt{Contract: control.SetupContract, Plan: plan.Plan, Report: report.Report, State: "accepted"}
	wrong := receipt
	wrong.Report.Digest = digest
	if box.AcknowledgeSetup(context.Background(), wrong) == nil {
		t.Fatal("wrong receipt cleared outbox")
	}
	if e = box.AcknowledgeSetup(context.Background(), receipt); e != nil {
		t.Fatal(e)
	}
	box.dir.Close()
	box, e = openSetupOutbox(cfg)
	if e != nil {
		t.Fatal(e)
	}
	defer box.dir.Close()
	r, e = box.PendingSetup(context.Background())
	if e != nil || r != nil {
		t.Fatal("receipt not durable")
	}
	// Existing malformed state is never overwritten.
	original, _ := d.Read("material.json", 4096)
	if _, e = d.Replace("material.json", []byte(`{}`)); e != nil {
		t.Fatal(e)
	}
	if _, e = loadSetupMaterial(cfg, d); e == nil {
		t.Fatal("malformed material accepted")
	}
	bad, _ := d.Read("material.json", 4096)
	if string(bad) != "{}" {
		t.Fatal("corrupt material overwritten")
	}
	if _, e = d.Replace("material.json", original); e != nil {
		t.Fatal(e)
	}
	mismatch := m
	mismatch.Reality.Pubkey = "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
	badPublic, _ := json.Marshal(mismatch)
	if _, e = d.Replace("material.json", badPublic); e != nil {
		t.Fatal(e)
	}
	if _, e = loadSetupMaterial(cfg, d); e == nil {
		t.Fatal("public/private key mismatch accepted")
	}
	after, _ := d.Read("material.json", 4096)
	if string(after) != string(badPublic) {
		t.Fatal("mismatched key overwritten")
	}
	if e = os.Remove(filepath.Join(root, "setup/material.json")); e != nil {
		t.Fatal(e)
	}
	if _, e = loadSetupMaterial(cfg, d); e == nil {
		t.Fatal("missing established key silently regenerated")
	}
	if _, e = d.Replace("material.json", original); e != nil {
		t.Fatal(e)
	}
	if e = os.Chmod(filepath.Join(root, "setup/material.json"), 0644); e != nil {
		t.Fatal(e)
	}
	if _, e = loadSetupMaterial(cfg, d); e == nil {
		t.Fatal("public private-key file accepted")
	}
}

func TestSetupRuntimePolicyAllowsAnyNextNodeAndRejectsUnapprovedSocket(t *testing.T) {
	node := domain.ID("node_11111111111111111111111111111111")
	next := domain.ID("node_22222222222222222222222222222222")
	ref := control.LocalMaterial{ID: "material_11111111111111111111111111111111", Purpose: "reality_private_key"}
	spec := control.SocketSpec{Address: "127.0.0.1", Transport: "tcp", RealityKey: &ref, RealityDestination: "127.0.0.1:19443", ServerNames: []string{"test.local"}, ShortIDs: []string{"0123456789abcdef"}}
	pin := control.Pin{ID: "setup_11111111111111111111111111111111", Revision: 1}
	pin.Digest, _ = control.ComponentDigest(spec)
	cfg := config.Agent{Control: &config.AgentControl{NodeID: string(node)}, Runtime: &config.AgentRuntime{Setup: &config.SetupPolicy{Choices: control.SetupChoices{AllowedNextNodes: []domain.ID{}}}, Provisioning: &config.Provisioning{Sockets: []control.PinnedSocketSpecV2{{Pin: pin, Spec: spec, PoolFirst: 19000, PoolLast: 19002}}}}}
	// This test isolates local approval validation; bundle structural validation is separate.
	b := control.BundleV2{NodeID: node, DNS: cfg.Runtime.Provisioning.DNS, Listeners: []control.ListenerV2{{Socket: control.SocketV2{Address: spec.Address, Port: 19000, Transport: spec.Transport, RealityKey: spec.RealityKey, RealityDestination: spec.RealityDestination, ServerNames: spec.ServerNames, ShortIDs: spec.ShortIDs}}}}
	b.Listeners[0].Tail.Hops = []control.HopSpec{{NodeConfig: pin, Endpoint: control.ProxyEndpoint{Protocol: domain.VLESS}}, {NodeID: next}}
	if e := validateSetupBundle(cfg, b); e != nil {
		t.Fatal("any ready next node should be allowed", e)
	}
	b.Listeners[0].Tail.Hops[1].NodeID = "node_33333333333333333333333333333333"
	if e := validateSetupBundle(cfg, b); e != nil {
		t.Fatal("any other next node should also be allowed", e)
	}
	b.Listeners[0].Tail.Hops = b.Listeners[0].Tail.Hops[:1]
	b.Listeners[0].Socket.RealityDestination = "127.0.0.1:19444"
	if validateSetupBundle(cfg, b) == nil {
		t.Fatal("unapproved socket")
	}
}

func TestSetupProtectsLocalPortOverlapWithoutBlockingRemoteControlNumber(t *testing.T) {
	loops := control.LoopInventory{LocalAddresses: []netip.Addr{netip.MustParseAddr("127.0.0.1")}, ProtectedEndpoints: []netip.AddrPort{netip.MustParseAddrPort("203.0.113.1:443")}}
	if setupListenProtected(loops, netip.MustParseAddr("0.0.0.0"), 443) {
		t.Fatal("remote control number blocked a local listener")
	}
	loops.ProtectedEndpoints = append(loops.ProtectedEndpoints, netip.MustParseAddrPort("127.0.0.1:443"))
	if !setupListenProtected(loops, netip.MustParseAddr("0.0.0.0"), 443) {
		t.Fatal("local protected endpoint not protected")
	}
	if setupListenProtected(loops, netip.MustParseAddr("127.0.0.2"), 443) {
		t.Fatal("disjoint local address rejected")
	}
	loops.ProtectedEndpoints = []netip.AddrPort{netip.MustParseAddrPort("0.0.0.0:443")}
	if !setupListenProtected(loops, netip.MustParseAddr("127.0.0.2"), 443) {
		t.Fatal("wildcard local endpoint not protected")
	}
}

func TestSetupSelectedCanaryRetainsIndependentApprovedSet(t *testing.T) {
	a := netip.MustParseAddrPort("127.0.0.1:19001")
	b := netip.MustParseAddrPort("127.0.0.1:19002")
	original := []netip.AddrPort{a, b}
	ordered := setupCanaries(original, b)
	if len(ordered) != 2 || ordered[0] != b || ordered[1] != a || original[0] != a {
		t.Fatal("selected canary ignored or approved set mutated")
	}
	if setupCanaries(original, netip.MustParseAddrPort("127.0.0.1:19003")) != nil {
		t.Fatal("unapproved canary selected")
	}
}
