package control

import (
	"bytes"
	"encoding/json"
	"github.com/nicccce/meshstrata/internal/domain"
	"net/netip"
	"strings"
	"testing"
	"time"
)

func TestSetupStrictEnvelopeIsolation(t *testing.T) {
	node := domain.ID("node_11111111111111111111111111111111")
	pin := Pin{ID: "setup_11111111111111111111111111111111", Revision: 1, Digest: strings.Repeat("a", 64)}
	m := SetupSession{SessionV2: SessionV2{Message: Message{Version: 2, Type: "setup_receipt", MessageID: "msg_11111111111111111111111111111111", NodeID: node, SentAt: time.Now().UTC()}, SessionID: "session_11111111111111111111111111111111"}, SetupReceipt: &SetupReceipt{Contract: SetupContract, Plan: pin, Report: pin, State: "accepted"}}
	raw, _ := json.Marshal(m)
	if _, e := DecodeSetupSession(raw, node); e != nil {
		t.Fatal(e)
	}
	if _, e := DecodeSessionV2(raw, node); e == nil {
		t.Fatal("legacy decoder accepted extension")
	}
	if _, e := Decode(raw, node); e == nil {
		t.Fatal("v1 accepted extension")
	}
	other := domain.ID("node_22222222222222222222222222222222")
	if _, e := DecodeSetupSession(raw, other); e == nil {
		t.Fatal("cross node")
	}
	for _, bad := range [][]byte{bytes.Replace(raw, []byte(`"version":2`), []byte(`"version":2,"version":2`), 1), bytes.Replace(raw, []byte(`"version":2`), []byte(`"Version":2`), 1), bytes.Replace(raw, []byte(`"revision":1`), []byte(`"revision":null`), 1), bytes.Replace(raw, []byte(`"state":"accepted"`), []byte(`"state":"accepted","secret":"never"`), 1)} {
		if _, e := DecodeSetupSession(bad, node); e == nil {
			t.Fatal("invalid field accepted")
		}
	}
	m.Command = &Command{}
	raw, _ = json.Marshal(m)
	if _, e := DecodeSetupSession(raw, node); e == nil {
		t.Fatal("mixed payload")
	}
}

func TestSetupExtensionPreservesExistingObservationTextTypes(t *testing.T) {
	node := domain.ID("node_11111111111111111111111111111111")
	pin := Pin{ID: "setup_11111111111111111111111111111111", Revision: 1, Digest: strings.Repeat("a", 64)}
	now := time.Now().UTC()
	base := SessionV2{Message: Message{Version: 2, Type: "observation", MessageID: "msg_11111111111111111111111111111111", NodeID: node, SentAt: now}, SessionID: "session_11111111111111111111111111111111", ObservationReport: &ObservationReportV2{ID: "observation_11111111111111111111111111111111", Egress: &EgressObservationV2{NodeID: node, NodeRevision: 1, DNS: pin, Target: pin, Interface: "lo", SourceIP: netip.MustParseAddr("127.0.0.1"), Probe: netip.MustParseAddrPort("127.0.0.1:19444"), ObservedAt: now, ExpiresAt: now.Add(time.Minute)}}}
	raw, _ := json.Marshal(base)
	if _, e := DecodeSetupSession(raw, node); e != nil {
		t.Fatal("setup extension rejected ordinary observation", e)
	}
	mixed := SetupSession{SessionV2: base, SetupReceipt: &SetupReceipt{Contract: SetupContract, Plan: pin, Report: pin, State: "accepted"}}
	raw, _ = json.Marshal(mixed)
	if _, e := DecodeSetupSession(raw, node); e == nil {
		t.Fatal("mixed base and setup payload accepted")
	}
}

func TestSetupUsesDistinctComponentIDsAndAllocatedDNSVersion(t *testing.T) {
	choices := SetupChoices{Protocol: domain.VLESS, ListenAddress: "127.0.0.1", PoolFirst: 19000, PoolLast: 19002, AdvertiseHost: "127.0.0.1", RealityDestination: "127.0.0.1:19443", ServerNames: []string{"test.local"}, DNS: SetupDNS{Bootstrap: []string{"127.0.0.1"}, Resolvers: []string{"127.0.0.1"}}, Canary: SetupCanary{Host: "127.0.0.1", Port: 19444}, AllowedNextNodes: []domain.ID{}}
	digest, _ := ComponentDigest(choices)
	plan := SetupPlan{Contract: SetupContract, NodeID: "node_11111111111111111111111111111111", NodeRevision: 7, Plan: Pin{ID: "setup_11111111111111111111111111111111", Revision: 2, Digest: digest}, ExpiresAt: time.Now().UTC().Add(time.Minute), Choices: choices}
	reality := SetupReality{Material: LocalMaterial{ID: "material_11111111111111111111111111111111", Purpose: "reality_private_key"}, Pubkey: "AQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQE", ShortIDs: []string{"0123456789abcdef"}}
	dns, socks, _, e := SetupCandidate(plan, reality)
	if e != nil {
		t.Fatal(e)
	}
	if dns.Pin.ID == socks[0].Pin.ID || dns.Pin.ID == plan.Plan.ID || socks[0].Pin.ID == plan.Plan.ID || dns.Pin.Revision != 2 || socks[0].Pin.Revision != 1 {
		t.Fatal("component identity/version collision")
	}
	if d, _ := ComponentDigest(socks[0].Spec); d != socks[0].Pin.Digest {
		t.Fatal("socket pin not canonical")
	}
}
