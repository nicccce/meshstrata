package control

import (
	"bytes"
	"context"
	"encoding/base64"
	"sync/atomic"
	"testing"
	"time"

	protocol "github.com/nicccce/meshstrata/internal/control"
	"github.com/nicccce/meshstrata/internal/controltest"
	"github.com/nicccce/meshstrata/internal/domain"
)

type setupSink struct{ calls atomic.Int32 }

func (s *setupSink) RecordSetupReport(ctx context.Context, node domain.ID, r protocol.SetupReport) (protocol.SetupReceipt, error) {
	if !protocol.SessionFromContext(ctx).Valid() || !node.Valid() {
		return protocol.SetupReceipt{}, ErrUnavailable
	}
	s.calls.Add(1)
	return protocol.SetupReceipt{Contract: protocol.SetupContract, Plan: r.Plan, Report: r.Report, State: "accepted"}, nil
}
func wireSetupReport(t *testing.T, node domain.ID) protocol.SetupReport {
	t.Helper()
	choices := protocol.SetupChoices{Protocol: domain.VLESS, ListenAddress: "127.0.0.1", PoolFirst: 19000, PoolLast: 19003, AdvertiseHost: "127.0.0.1", RealityDestination: "127.0.0.1:19443", ServerNames: []string{"test.local"}, DNS: protocol.SetupDNS{Bootstrap: []string{"127.0.0.1"}, Resolvers: []string{"127.0.0.1"}}, Canary: protocol.SetupCanary{Host: "127.0.0.1", Port: 19444}, AllowedNextNodes: []domain.ID{}}
	d, _ := protocol.ComponentDigest(choices)
	p := protocol.SetupPlan{Contract: protocol.SetupContract, NodeID: node, NodeRevision: 1, Plan: protocol.Pin{ID: controltest.ID("setup"), Revision: 1, Digest: d}, ExpiresAt: time.Now().UTC().Add(time.Minute), Choices: choices}
	reality := protocol.SetupReality{Material: protocol.LocalMaterial{ID: controltest.ID("material"), Purpose: "reality_private_key"}, Pubkey: base64.RawURLEncoding.EncodeToString(bytes.Repeat([]byte{1}, 32)), ShortIDs: []string{"0123456789abcdef"}}
	dns, socks, ep, e := protocol.SetupCandidate(p, reality)
	if e != nil {
		t.Fatal(e)
	}
	r := protocol.SetupReport{Contract: protocol.SetupContract, Plan: p.Plan, Report: protocol.Pin{ID: controltest.ID("report"), Revision: 1}, NodeRevision: 1, ApprovedChoicesDigest: d, Reality: reality, ApprovedDNS: dns, ApprovedSockets: socks, EndpointPublic: ep, TopologyDigest: d, Canary: choices.Canary, CreatedAt: time.Now().UTC()}
	r.Report.Digest, _ = r.Digest()
	return r
}
func TestSetupMTLSNegotiationCurrentSessionAndReconnect(t *testing.T) {
	f := wsSetup(t)
	f.control.o.EnableV2 = true
	f.control.o.RequireRuntime = true
	sink := new(setupSink)
	f.control.o.Setup = sink
	c, session := f.dialV2Protocol(t, protocol.SubprotocolV2Setup)
	hello := f.v2Envelope("hello", session)
	hello.RecoveryFormat = 2
	hello.Hello = &protocol.Hello{NodeID: f.materials.NodeID, Runtime: true, RevocationEpoch: 1, PendingResults: []protocol.Result{}}
	if e := c.WriteJSON(hello); e != nil {
		t.Fatal(e)
	}
	report := wireSetupReport(t, f.materials.NodeID)
	m := protocol.SetupSession{SessionV2: f.v2Envelope("setup_report", session), SetupReport: &report}
	if e := c.WriteJSON(m); e != nil {
		t.Fatal(e)
	}
	_, raw, e := c.ReadMessage()
	if e != nil {
		t.Fatal(e)
	}
	receipt, e := protocol.DecodeSetupSession(raw, f.materials.NodeID)
	if e != nil || receipt.SetupReceipt == nil || receipt.SetupReceipt.Report != report.Report || receipt.SessionID != session {
		t.Fatal("report receipt binding", e)
	}
	fresh, next := f.dialV2Protocol(t, protocol.SubprotocolV2Setup)
	hello.SessionID = next
	if e = fresh.WriteJSON(hello); e != nil {
		t.Fatal(e)
	}
	if e = fresh.WriteJSON(m); e != nil {
		t.Fatal(e)
	}
	if _, _, e = fresh.ReadMessage(); e == nil {
		t.Fatal("old session accepted on replacement socket")
	}
	if sink.calls.Load() != 1 {
		t.Fatal("stale session reached persistence")
	}
	fresh, next = f.dialV2Protocol(t, protocol.SubprotocolV2Setup)
	hello.SessionID = next
	fresh.WriteJSON(hello)
	m.SessionID = next
	fresh.WriteJSON(m)
	_, raw, e = fresh.ReadMessage()
	if e != nil {
		t.Fatal(e)
	}
	receipt, e = protocol.DecodeSetupSession(raw, f.materials.NodeID)
	if e != nil || receipt.SetupReceipt.Report != report.Report || receipt.SessionID != next {
		t.Fatal("new session exact report retry", e)
	}
	if sink.calls.Load() != 2 {
		t.Fatal("report missing")
	}
	// A base V2 socket never gains permission to send setup fields.
	old, oldSession := f.dialV2(t)
	hello.SessionID = oldSession
	old.WriteJSON(hello)
	m.SessionID = oldSession
	old.WriteJSON(m)
	if _, _, e = old.ReadMessage(); e == nil {
		t.Fatal("unnegotiated setup accepted")
	}
	if sink.calls.Load() != 2 {
		t.Fatal("legacy setup reached store")
	}
}
