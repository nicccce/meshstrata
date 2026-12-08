package control

import (
	"context"
	"errors"
	"github.com/gorilla/websocket"
	protocol "github.com/nicccce/meshstrata/internal/control"
	"github.com/nicccce/meshstrata/internal/domain"
	"strings"
	"testing"
	"time"
)

func TestUsageAuthenticatedSessionCancelLateAndLegacy(t *testing.T) {
	f := wsSetup(t)
	f.control.o.EnableResources = true
	f.control.o.EnableUsage = true
	node := f.materials.NodeID
	identity := protocol.UsageIdentity{EntryID: domain.ID("entry_11111111111111111111111111111111"), IdentityID: domain.ID("identity_11111111111111111111111111111111"), Generation: 1}
	entries := []protocol.UsageIdentity{identity}
	legacy := f.dial(t)
	f.hello(t, legacy)
	if _, e := f.control.ReadUsage(context.Background(), node, entries); !errors.Is(e, ErrUsageUnsupported) {
		t.Fatal(e)
	}
	legacy.Close()
	resourceWait(t, func() bool { return !f.control.Connected(node) })
	offer := Subprotocol + protocol.ResourceSuffix + protocol.UsageSuffix
	dialer := websocket.Dialer{TLSClientConfig: f.config, Subprotocols: []string{offer}}
	conn, _, err := dialer.Dial("wss"+strings.TrimPrefix(f.http.URL, "https")+"/control/v1", nil)
	if err != nil {
		t.Fatal(err)
	}
	defer conn.Close()
	var welcome protocol.ResourceMessage
	if err := conn.ReadJSON(&welcome); err != nil || conn.Subprotocol() != offer {
		t.Fatal(err)
	}
	f.hello(t, conn)
	peer := f.control.resourcePeer(node)
	peer.write.Lock()
	_, writeErr := f.control.ReadUsage(context.Background(), node, entries)
	peer.write.Unlock()
	if !errors.Is(writeErr, ErrUsageBusy) {
		t.Fatal("busy writer misreported as offline", writeErr)
	}
	type outcome struct {
		s protocol.UsageSnapshot
		e error
	}
	start := func(ctx context.Context) (protocol.UsageMessage, <-chan outcome) {
		ch := make(chan outcome, 1)
		go func() { s, e := f.control.ReadUsage(ctx, node, entries); ch <- outcome{s, e} }()
		var m protocol.UsageMessage
		conn.SetReadDeadline(time.Now().Add(2 * time.Second))
		if err := conn.ReadJSON(&m); err != nil || m.Type != "usage_query" || m.SessionID != welcome.SessionID || m.Request.Entries[0] != identity {
			t.Fatal(m, err)
		}
		return m, ch
	}
	reply := func(m protocol.UsageMessage, generation domain.Revision) {
		id := identity
		id.Generation = generation
		z := protocol.UsageZero()
		m.Type = "usage_result"
		m.Request = nil
		m.Snapshot = &protocol.UsageSnapshot{StartedAt: time.Now(), FinishedAt: time.Now(), Entries: []protocol.UsageEntry{{UsageIdentity: id, State: "available", Stats: &z}}}
		if err := conn.WriteJSON(m); err != nil {
			t.Fatal(err)
		}
	}
	ctx, cancel := context.WithCancel(context.Background())
	old, done := start(ctx)
	if _, err := f.control.ReadUsage(context.Background(), node, entries); !errors.Is(err, ErrUsageBusy) {
		t.Fatal("busy", err)
	}
	cancel()
	if r := <-done; !errors.Is(r.e, context.Canceled) {
		t.Fatal(r.e)
	}
	var canceled protocol.UsageMessage
	if err := conn.ReadJSON(&canceled); err != nil || canceled.Type != "usage_cancel" || canceled.RequestID != old.RequestID {
		t.Fatal(canceled, err)
	}
	q, done := start(context.Background())
	reply(old, 1)
	reply(q, 2)
	if r := <-done; !errors.Is(r.e, ErrUsageUnavailable) {
		t.Fatal("wrong generation", r)
	}
	q, done = start(context.Background())
	reply(q, 1)
	if r := <-done; r.e != nil || r.s.Entries[0].Stats.Connections != "0" {
		t.Fatal("empty", r)
	}
	_, done = start(context.Background())
	conn.Close()
	if r := <-done; !errors.Is(r.e, ErrUsageOffline) {
		t.Fatal("disconnect", r.e)
	}
}
