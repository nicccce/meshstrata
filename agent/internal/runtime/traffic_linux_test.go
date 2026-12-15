package runtime

import (
	"context"
	"os"
	"testing"
	"time"

	"github.com/nicccce/meshstrata/agent/internal/mihomo"
	"github.com/nicccce/meshstrata/internal/control"
	"github.com/nicccce/meshstrata/internal/controltest"
	"github.com/nicccce/meshstrata/internal/domain"
	"github.com/nicccce/meshstrata/internal/platform"
)

type trafficProcess struct{ *fakeKernel }

func (p trafficProcess) Start(ctx context.Context, binary string, args []string) (int, error) {
	_, err := p.fakeKernel.Start(ctx, binary, args)
	return os.Getpid(), err
}

func (p trafficProcess) Status(context.Context) (platform.Status, error) {
	return platform.Status{Running: p.running.Load(), PID: os.Getpid()}, nil
}

func TestReadTrafficUsesLiveBindingsAndRejectsUnknownListeners(t *testing.T) {
	chain := controltest.Chain()
	bundle := chain[2]
	auth := *chain[0].Listeners[0].Entry
	bundle.Listeners[0].Internal = nil
	bundle.Listeners[0].Entry = &auth
	f := newNodeFixture(t, bundle.NodeID)
	auth.ExpiresAt = f.now.Add(time.Hour)
	v2Options(f)
	kernel := &usageFake{fakeKernel: f.kernel}
	f.opts.Kernel = kernel
	f.opts.Process = trafficProcess{f.kernel}
	r := launch(t, f.opts)
	if out, err := r.Execute(context.Background(), f.v2Command(bundle)); err != nil || out.Verification != domain.Verified {
		t.Fatal(out, err)
	}
	listener := string(bundle.Listeners[0].Socket.ListenerID)
	kernel.rows = []mihomo.UsageConnection{{ID: "local-connection", ListenerID: listener, Stats: control.UsageStats{Connections: "1", Uploaded: "5", Downloaded: "7", Total: "12"}}}
	out, err := r.ReadTraffic(context.Background())
	want := control.UsageIdentity{EntryID: auth.EntryID, IdentityID: auth.IdentityID, Generation: auth.Generation}
	if err != nil || out.ProcessStart == "" || out.Listeners[listener] != want || len(out.Connections) != 1 {
		t.Fatal("current entry binding unavailable", err)
	}
	kernel.rows[0].ListenerID = "foreign"
	if _, err := r.ReadTraffic(context.Background()); err == nil {
		t.Fatal("unknown listener was attributed")
	}
	kernel.rows = nil
	f.clock.set(auth.ExpiresAt)
	if _, err := r.ReadTraffic(context.Background()); err == nil {
		t.Fatal("expired authorization accepted")
	}
}
