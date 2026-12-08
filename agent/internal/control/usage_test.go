package control

import (
	"context"
	"encoding/json"
	protocol "github.com/nicccce/meshstrata/internal/control"
	"github.com/nicccce/meshstrata/internal/domain"
	"testing"
	"time"
)

func TestUsageReaderBoundedCancellationAndNoIdleSampling(t *testing.T) {
	var reader usageReader
	defer reader.close()
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	started, stopped := make(chan struct{}, 1), make(chan struct{}, 1)
	responses := make(chan protocol.UsageMessage, 2)
	collect := func(ctx context.Context, _ protocol.UsageRequest) (protocol.UsageSnapshot, error) {
		started <- struct{}{}
		<-ctx.Done()
		stopped <- struct{}{}
		return protocol.UsageSnapshot{}, ctx.Err()
	}
	write := func(raw []byte) error {
		var m protocol.UsageMessage
		json.Unmarshal(raw, &m)
		responses <- m
		return nil
	}
	id := domain.ID("q_11111111111111111111111111111111")
	q := protocol.UsageRequest{ID: id, Deadline: time.Now().Add(time.Second)}
	m := protocol.UsageMessage{Type: "usage_query", RequestID: id, Request: &q}
	select {
	case <-started:
		t.Fatal("idle sample")
	default:
	}
	if err := reader.receive(ctx, m, collect, write); err != nil {
		t.Fatal(err)
	}
	<-started
	if err := reader.receive(ctx, m, collect, write); err != nil {
		t.Fatal(err)
	}
	if (<-responses).ErrorCode != "busy" {
		t.Fatal("unbounded concurrency")
	}
	m.Type = "usage_cancel"
	m.Request = nil
	if err := reader.receive(ctx, m, collect, write); err != nil {
		t.Fatal(err)
	}
	select {
	case <-stopped:
	case <-time.After(time.Second):
		t.Fatal("not cancelled")
	}
}
