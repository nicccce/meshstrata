package control

import (
	"context"
	"errors"
	"net/http"
	"testing"
	"time"

	"github.com/gorilla/websocket"
	protocol "github.com/nicccce/meshstrata/internal/control"
)

type unsupportedSetupOutbox struct{ called bool }

func (o *unsupportedSetupOutbox) PendingSetup(context.Context) (*protocol.SetupReport, error) {
	o.called = true
	return nil, ErrUnavailable
}
func (o *unsupportedSetupOutbox) AcknowledgeSetup(context.Context, protocol.SetupReceipt) error {
	o.called = true
	return ErrUnavailable
}
func TestSetupOldControllerExplicitlyUnsupportedWithoutNewFields(t *testing.T) {
	server, config := testServer(t, func(w http.ResponseWriter, r *http.Request) {
		up := websocket.Upgrader{Subprotocols: []string{protocol.SubprotocolV2}}
		c, e := up.Upgrade(w, r, nil)
		if e != nil {
			return
		}
		defer c.Close()
		c.SetReadDeadline(time.Now().Add(time.Second))
		if _, _, e = c.ReadMessage(); e == nil {
			t.Error("setup client sent unnegotiated fields")
		}
	})
	o := clientOptions(server, config, &v2Runtime{fakeRuntime: &fakeRuntime{}})
	o.EnableV2 = true
	box := new(unsupportedSetupOutbox)
	o.Setup = box
	c, e := New(o)
	if e != nil {
		t.Fatal(e)
	}
	defer c.Close()
	if e = c.runOnce(context.Background(), func() {}); !errors.Is(e, ErrSetupUnsupported) {
		t.Fatal("old peer not explicit unsupported", e)
	}
	if box.called {
		t.Fatal("old peer reached setup outbox")
	}
}
