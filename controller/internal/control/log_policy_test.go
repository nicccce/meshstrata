package control

import (
	"context"
	"errors"
	"github.com/gorilla/websocket"
	protocol "github.com/nicccce/meshstrata/internal/control"
	"github.com/nicccce/meshstrata/internal/logging"
	"strings"
	"testing"
	"time"
)

func TestLogPolicyNegotiatedSessionLegacyAndLateResponse(t *testing.T) {
	f := wsSetup(t)
	f.control.o.EnableResources = true
	f.control.o.EnableLogPolicy = true
	node := f.materials.NodeID
	legacy := f.dial(t)
	f.hello(t, legacy)
	if _, _, e := f.control.ReadLogPolicy(context.Background(), node, nil); !errors.Is(e, ErrLogPolicyUnsupported) {
		t.Fatal(e)
	}
	legacy.Close()
	resourceWait(t, func() bool { return !f.control.Connected(node) })
	offer := Subprotocol + protocol.ResourceSuffix + protocol.LogPolicySuffix
	dialer := websocket.Dialer{TLSClientConfig: f.config, Subprotocols: []string{offer}}
	conn, _, e := dialer.Dial("wss"+strings.TrimPrefix(f.http.URL, "https")+"/control/v1", nil)
	if e != nil {
		t.Fatal(e)
	}
	defer conn.Close()
	var welcome protocol.ResourceMessage
	if e = conn.ReadJSON(&welcome); e != nil {
		t.Fatal(e)
	}
	f.hello(t, conn)
	command := logging.ManagedPolicy{Authority: strings.Repeat("a", 26), Revision: 3, Policy: logging.Spec("warn", logging.DefaultPolicy())}
	type outcome struct {
		report logging.PolicyReport
		err    error
	}
	start := func(ctx context.Context) (protocol.LogPolicyMessage, <-chan outcome) {
		done := make(chan outcome, 1)
		go func() { r, _, e := f.control.ReadLogPolicy(ctx, node, &command); done <- outcome{r, e} }()
		var m protocol.LogPolicyMessage
		conn.SetReadDeadline(time.Now().Add(time.Second))
		if e := conn.ReadJSON(&m); e != nil || m.Type != "log_policy_query" || m.SessionID != welcome.SessionID || m.Desired == nil || !m.Desired.Equal(command) {
			t.Fatal(m, e)
		}
		return m, done
	}
	send := func(m protocol.LogPolicyMessage) {
		m.Type = "log_policy_report"
		m.Desired = nil
		m.Deadline = nil
		m.Report = &logging.PolicyReport{Authority: command.Authority, Revision: command.Revision, Policy: command.Policy, Source: "management", EffectiveLevel: "warn", DebugState: "stopped", ObservedAt: time.Now().UTC(), Logging: logging.PolicyHealth{State: "ready", Dropped: "0"}}
		if e := conn.WriteJSON(m); e != nil {
			t.Fatal(e)
		}
	}
	ctx, cancel := context.WithCancel(context.Background())
	old, done := start(ctx)
	if _, _, e := f.control.ReadLogPolicy(context.Background(), node, &command); !errors.Is(e, ErrLogPolicyBusy) {
		t.Fatal(e)
	}
	cancel()
	if r := <-done; !errors.Is(r.err, context.Canceled) {
		t.Fatal(r.err)
	}
	current, done := start(context.Background())
	send(old)
	send(current)
	if r := <-done; r.err != nil || r.report.Revision != 3 {
		t.Fatal(r)
	}
	_, done = start(context.Background())
	conn.Close()
	if r := <-done; !errors.Is(r.err, ErrLogPolicyOffline) {
		t.Fatal(r)
	}
}
