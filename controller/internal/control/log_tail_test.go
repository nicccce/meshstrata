package control

import (
	"context"
	"errors"
	"strings"
	"testing"
	"time"

	"github.com/gorilla/websocket"
	protocol "github.com/nicccce/meshstrata/internal/control"
	"github.com/nicccce/meshstrata/internal/logging"
)

func TestLogTailNegotiationIsolationAndBounds(t *testing.T) {
	f := wsSetup(t)
	f.control.o.EnableResources = true
	f.control.o.EnableLogTail = true
	node := f.materials.NodeID
	limits := protocol.LogLimits{MaxLines: 1, MaxBytes: 512}
	legacy := f.dial(t)
	f.hello(t, legacy)
	if _, err := f.control.ReadLogTail(context.Background(), node, limits); !errors.Is(err, ErrLogUnsupported) {
		t.Fatalf("legacy session: %v", err)
	}
	legacy.Close()
	resourceWait(t, func() bool { return !f.control.Connected(node) })

	offer := Subprotocol + protocol.ResourceSuffix + protocol.LogTailSuffix
	d := websocket.Dialer{TLSClientConfig: f.config, Subprotocols: []string{offer}}
	conn, _, err := d.Dial("wss"+strings.TrimPrefix(f.http.URL, "https")+"/control/v1", nil)
	if err != nil {
		t.Fatal(err)
	}
	defer conn.Close()
	var welcome protocol.ResourceMessage
	if err := conn.ReadJSON(&welcome); err != nil || conn.Subprotocol() != offer || welcome.Type != "resource_welcome" {
		t.Fatal(welcome, err)
	}
	f.hello(t, conn)

	type outcome struct {
		tail logging.TailResult
		err  error
	}
	start := func(ctx context.Context) (protocol.LogMessage, <-chan outcome) {
		ch := make(chan outcome, 1)
		go func() { tail, err := f.control.ReadLogTail(ctx, node, limits); ch <- outcome{tail, err} }()
		var m protocol.LogMessage
		conn.SetReadDeadline(time.Now().Add(2 * time.Second))
		if err := conn.ReadJSON(&m); err != nil || m.Type != "log_query" || m.Limits == nil || *m.Limits != limits || m.SessionID != welcome.SessionID || m.NodeID != node {
			t.Fatal(m, err)
		}
		return m, ch
	}
	send := func(m protocol.LogMessage, records []logging.TailRecord) {
		m.Type, m.Limits, m.Result = "log_result", nil, &logging.TailResult{Records: records}
		if err := conn.WriteJSON(m); err != nil {
			t.Fatal(err)
		}
	}
	expiring, cancel := context.WithTimeout(context.Background(), 100*time.Millisecond)
	defer cancel()
	old, done := start(expiring)
	if _, err := f.control.ReadLogTail(context.Background(), node, limits); !errors.Is(err, ErrLogBusy) {
		t.Fatal("concurrent request", err)
	}
	if result := <-done; !errors.Is(result.err, context.DeadlineExceeded) {
		t.Fatal("request did not expire", result)
	}
	q, done := start(context.Background())
	send(old, []logging.TailRecord{})
	record := logging.TailRecord{Time: time.Now().UTC(), Level: "WARN", Message: "arbitrary private material", Request: "invalid id"}
	send(q, []logging.TailRecord{record})
	if result := <-done; result.err != nil || len(result.tail.Records) != 1 || result.tail.Records[0].Message != "Runtime diagnostic" || result.tail.Records[0].Request != "" {
		t.Fatal("late or unfiltered result", result)
	}
	q, done = start(context.Background())
	send(q, []logging.TailRecord{record, record})
	if result := <-done; !errors.Is(result.err, ErrLogUnavailable) {
		t.Fatal("accepted over-budget response", result)
	}
	_, done = start(context.Background())
	conn.Close()
	if result := <-done; !errors.Is(result.err, ErrLogOffline) {
		t.Fatal("disconnect", result)
	}
}
