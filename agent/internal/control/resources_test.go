package control

import (
	"context"
	"crypto/tls"
	"encoding/json"
	"github.com/gorilla/websocket"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync/atomic"
	"testing"
	"time"

	protocol "github.com/nicccce/meshstrata/internal/control"
	"github.com/nicccce/meshstrata/internal/domain"
)

func TestResourceCollectorCancelBusyReplayAndSessionFence(t *testing.T) {
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	session, _ := domain.NewID("session")
	qid, _ := domain.NewID("reswire")
	other, _ := domain.NewID("reswire")
	var calls atomic.Int32
	started := make(chan struct{}, 1)
	responses := make(chan protocol.ResourceMessage, 8)
	c := newResourceCollector(ctx, testNode(), session, func(ctx context.Context, _ protocol.ResourceRequest) (protocol.ResourceSnapshot, error) {
		calls.Add(1)
		started <- struct{}{}
		<-ctx.Done()
		return protocol.ResourceSnapshot{}, ctx.Err()
	}, time.Now, func(b []byte) error {
		m, e := protocol.DecodeResource(b, testNode())
		if e == nil {
			responses <- m
		}
		return e
	})
	defer c.close()
	message := func(kind string, id domain.ID) []byte {
		mid, _ := domain.NewID("msg")
		m := protocol.ResourceMessage{Version: 1, Type: kind, MessageID: mid, NodeID: testNode(), SessionID: session, SentAt: time.Now()}
		if kind == "resource_query" {
			m.Request = &protocol.ResourceRequest{ID: id, WindowMS: 1000, Deadline: time.Now().Add(5 * time.Second)}
		} else {
			m.CancelID = id
		}
		b, _ := json.Marshal(m)
		return b
	}
	query := message("resource_query", qid)
	if c.receive(query) != nil {
		t.Fatal("query refused")
	}
	<-started
	if c.receive(query) != nil || calls.Load() != 1 {
		t.Fatal("duplicate sampled twice")
	}
	if c.receive(message("resource_query", other)) != nil {
		t.Fatal("busy request disconnected")
	}
	select {
	case r := <-responses:
		if r.Result.ID != other || r.Result.ErrorCode != "RESOURCE_BUSY" {
			t.Fatal(r)
		}
	case <-time.After(time.Second):
		t.Fatal("no busy response")
	}
	if c.receive(message("resource_cancel", qid)) != nil {
		t.Fatal("cancel refused")
	}
	select {
	case r := <-responses:
		if r.Result.ID != qid || r.Result.ErrorCode != "RESOURCE_CANCELLED" {
			t.Fatal(r)
		}
	case <-time.After(time.Second):
		t.Fatal("cancel did not stop collection")
	}
	if c.receive(query) != nil {
		t.Fatal("replay handling failed")
	}
	r := <-responses
	if r.Result.ErrorCode != "RESOURCE_EXPIRED" || calls.Load() != 1 {
		t.Fatal("replay sampled again")
	}
	var wrong protocol.ResourceMessage
	json.Unmarshal(query, &wrong)
	wrong.SessionID, _ = domain.NewID("session")
	bad, _ := json.Marshal(wrong)
	if c.receive(bad) == nil {
		t.Fatal("wrong session accepted")
	}
}

func TestResourceNewAgentFallsBackWithoutCollecting(t *testing.T) {
	serverTLS, clientConfig := clientTLS(t)
	hello := make(chan struct{}, 1)
	server := httptest.NewUnstartedServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		up := websocket.Upgrader{Subprotocols: []string{Subprotocol}}
		c, err := up.Upgrade(w, r, nil)
		if err != nil {
			return
		}
		defer c.Close()
		_, raw, err := c.ReadMessage()
		if err != nil {
			return
		}
		if m, err := protocol.Decode(raw, testNode()); err == nil && m.Type == "hello" {
			hello <- struct{}{}
		}
		for {
			if _, _, err := c.ReadMessage(); err != nil {
				return
			}
		}
	}))
	server.TLS = serverTLS
	server.StartTLS()
	defer server.Close()
	var calls atomic.Int32
	client, err := New(Options{URL: "wss" + strings.TrimPrefix(server.URL, "https") + "/control/v1", NodeID: testNode(), TLSConfig: func() (*tls.Config, error) { return clientConfig, nil }, Runtime: &fakeRuntime{}, Resources: func(context.Context, protocol.ResourceRequest) (protocol.ResourceSnapshot, error) {
		calls.Add(1)
		return protocol.ResourceSnapshot{}, ErrUnavailable
	}})
	if err != nil {
		t.Fatal(err)
	}
	ctx, cancel := context.WithCancel(context.Background())
	done := make(chan error, 1)
	go func() { done <- client.Run(ctx) }()
	defer func() { cancel(); client.Close(); <-done }()
	select {
	case <-hello:
	case <-time.After(time.Second):
		t.Fatal("legacy controller rejected new agent")
	}
	time.Sleep(20 * time.Millisecond)
	if calls.Load() != 0 {
		t.Fatal("sampled without negotiated request")
	}
}
