package control

import (
	"context"
	"errors"
	"strings"
	"sync/atomic"
	"testing"
	"time"

	"github.com/gorilla/websocket"
	protocol "github.com/nicccce/meshstrata/internal/control"
	"github.com/nicccce/meshstrata/internal/domain"
)

func resourceConnect(t *testing.T, f *wsFixture) (*websocket.Conn, domain.ID, <-chan protocol.ResourceMessage) {
	t.Helper()
	d := websocket.Dialer{TLSClientConfig: f.config, Subprotocols: []string{Subprotocol + protocol.ResourceSuffix}}
	c, resp, err := d.Dial("wss"+strings.TrimPrefix(f.http.URL, "https")+"/control/v1", nil)
	if resp != nil && resp.Body != nil {
		resp.Body.Close()
	}
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { c.Close() })
	_, raw, err := c.ReadMessage()
	if err != nil {
		t.Fatal(err)
	}
	w, err := protocol.DecodeResource(raw, f.materials.NodeID)
	if err != nil || w.Type != "resource_welcome" {
		t.Fatal("missing resource welcome", err)
	}
	f.hello(t, c)
	frames := make(chan protocol.ResourceMessage, 16)
	go func() {
		defer close(frames)
		for {
			_, raw, err := c.ReadMessage()
			if err != nil {
				return
			}
			v, err := protocol.DecodeResource(raw, f.materials.NodeID)
			if err != nil {
				return
			}
			frames <- v
		}
	}()
	return c, w.SessionID, frames
}
func resourceReceive(t *testing.T, frames <-chan protocol.ResourceMessage) protocol.ResourceMessage {
	t.Helper()
	select {
	case v, ok := <-frames:
		if !ok {
			t.Fatal("connection closed")
		}
		return v
	case <-time.After(time.Second):
		t.Fatal("missing resource frame")
	}
	return protocol.ResourceMessage{}
}
func resourceWait(t *testing.T, fn func() bool) {
	t.Helper()
	end := time.Now().Add(time.Second)
	for !fn() {
		if time.Now().After(end) {
			t.Fatal("resource state did not change")
		}
		time.Sleep(time.Millisecond)
	}
}

func TestResourceRequestCancellationStaleSessionAndTimeout(t *testing.T) {
	f := wsSetup(t)
	f.control.o.EnableResources = true
	var clock atomic.Int64
	clock.Store(time.Now().UnixNano())
	f.control.o.Now = func() time.Time { return time.Unix(0, clock.Load()).UTC() }
	c, session, frames := resourceConnect(t, f)
	node := f.materials.NodeID
	newID := func() domain.ID { id, _ := domain.NewID("resq"); return id }
	query := func(id domain.ID) ResourceView {
		v, e := f.control.QueryResources(context.Background(), node, id, 1000)
		if e != nil {
			t.Fatal(e)
		}
		return v
	}
	report := func(id domain.ID) {
		mid, _ := domain.NewID("msg")
		v := protocol.ResourceMessage{Version: 1, Type: "resource_result", NodeID: node, SessionID: session, MessageID: mid, SentAt: time.Now(), Result: &protocol.ResourceResult{ID: id, ErrorCode: "RESOURCE_UNAVAILABLE"}}
		if err := c.WriteJSON(v); err != nil {
			t.Fatal(err)
		}
	}
	id := newID()
	query(id)
	wire := resourceReceive(t, frames).Request.ID
	if v, e := f.control.QueryResources(context.Background(), node, id, 1000); e != nil || v.Query.State != "pending" {
		t.Fatal(v, e)
	}
	if _, e := f.control.QueryResources(context.Background(), node, id, 500); !errors.Is(e, ErrResourceConflict) {
		t.Fatal(e)
	}
	if _, e := f.control.QueryResources(context.Background(), node, newID(), 1000); !errors.Is(e, ErrResourceBusy) {
		t.Fatal(e)
	}
	report(newID())
	time.Sleep(10 * time.Millisecond)
	if v, _ := f.control.GetResources(node, id); v.Query.State != "pending" {
		t.Fatal("foreign request overwrote current")
	}
	report(wire)
	resourceWait(t, func() bool { v, _ := f.control.GetResources(node, id); return v.Query.State == "failed" })
	if _, e := f.control.QueryResources(context.Background(), node, newID(), 1000); !errors.Is(e, ErrResourceRate) {
		t.Fatal("rate limit", e)
	}
	clock.Add(int64(3 * time.Second))
	next := newID()
	query(next)
	nextWire := resourceReceive(t, frames).Request.ID
	if wire == nextWire {
		t.Fatal("reused internal nonce")
	}
	report(wire)
	if _, e := f.control.CancelResources(context.Background(), node, id); !errors.Is(e, ErrResourceStale) {
		t.Fatal(e)
	}
	v, e := f.control.CancelResources(context.Background(), node, next)
	if e != nil || v.Query.State != "cancelled" {
		t.Fatal(v, e)
	}
	if got := resourceReceive(t, frames); got.Type != "resource_cancel" || got.CancelID != nextWire {
		t.Fatal(got)
	}
	report(nextWire)
	time.Sleep(10 * time.Millisecond)
	if v, _ := f.control.GetResources(node, next); v.Query.State != "cancelled" || v.Snapshot != nil {
		t.Fatal("late cancelled result published")
	}
	clock.Add(int64(3 * time.Second))
	third := newID()
	query(third)
	resourceReceive(t, frames)
	c.Close()
	resourceWait(t, func() bool {
		v, _ := f.control.GetResources(node, third)
		return v.Query.State == "disconnected" && v.Connection == "offline"
	})
	c, session, frames = resourceConnect(t, f)
	clock.Add(int64(3 * time.Second))
	fourth := newID()
	query(fourth)
	lastWire := resourceReceive(t, frames).Request.ID
	clock.Add(int64(11 * time.Second))
	v, e = f.control.GetResources(node, fourth)
	if e != nil || v.Query.State != "timed_out" {
		t.Fatal(v, e)
	}
	report(lastWire)
	time.Sleep(10 * time.Millisecond)
	if v, _ := f.control.GetResources(node, fourth); v.Query.State != "timed_out" {
		t.Fatal("expired result published")
	}
	if f.sink.inserted.Load() != 0 {
		t.Fatal("resource query became a business execution result")
	}
}

func TestResourceLegacyUnsupportedAndCancelBeforeStart(t *testing.T) {
	f := wsSetup(t)
	f.control.o.EnableResources = true
	c := f.dial(t)
	f.hello(t, c)
	node := f.materials.NodeID
	v, e := f.control.GetResources(node, "")
	if e != nil || v.Capability != "unsupported" {
		t.Fatal(v, e)
	}
	id, _ := domain.NewID("resq")
	if _, e = f.control.QueryResources(context.Background(), node, id, 1000); !errors.Is(e, ErrResourceUnsupported) {
		t.Fatal(e)
	}
	if _, e = f.control.CancelResources(context.Background(), node, id); !errors.Is(e, ErrResourceStale) {
		t.Fatal(e)
	}
	if _, e = f.control.QueryResources(context.Background(), node, id, 1000); !errors.Is(e, ErrResourceStale) {
		t.Fatal("cancel-before-start was lost", e)
	}
}

func TestResourceV2ExtensionRetainsRecoverySession(t *testing.T) {
	f := wsSetup(t)
	f.control.o.EnableV2 = true
	f.control.o.EnableResources = true
	c, session := f.dialV2Protocol(t, protocol.SubprotocolV2+protocol.ResourceSuffix)
	hello := f.v2Envelope("hello", session)
	hello.RecoveryFormat = 2
	hello.Hello = &protocol.Hello{NodeID: f.materials.NodeID, Runtime: true, RevocationEpoch: 1, PendingResults: []protocol.Result{}}
	if err := c.WriteJSON(hello); err != nil {
		t.Fatal(err)
	}
	resourceWait(t, func() bool { return f.control.Connected(f.materials.NodeID) })
	id, _ := domain.NewID("resq")
	_, err := f.control.QueryResources(context.Background(), f.materials.NodeID, id, 1000)
	if err != nil {
		t.Fatal(err)
	}
	_, raw, err := c.ReadMessage()
	if err != nil {
		t.Fatal(err)
	}
	query, err := protocol.DecodeResource(raw, f.materials.NodeID)
	if err != nil || query.Type != "resource_query" || query.SessionID != session {
		t.Fatal(query, err)
	}
	if got, format := f.control.RecoverySession(f.materials.NodeID); got != string(session) || format != 2 {
		t.Fatal("resource query changed recovery capability")
	}
}
