package control

import (
	"context"
	"encoding/json"
	protocol "github.com/nicccce/meshstrata/internal/control"
	"sync"
	"time"
)

type usageReader struct {
	mu     sync.Mutex
	active *protocol.UsageRequest
	cancel context.CancelFunc
	wg     sync.WaitGroup
}

func (u *usageReader) receive(ctx context.Context, m protocol.UsageMessage, read func(context.Context, protocol.UsageRequest) (protocol.UsageSnapshot, error), write func([]byte) error) error {
	u.mu.Lock()
	defer u.mu.Unlock()
	if m.Type == "usage_cancel" {
		if u.active != nil && u.active.ID == m.RequestID {
			u.cancel()
		}
		return nil
	}
	if m.Type != "usage_query" {
		return ErrUnavailable
	}
	send := func(s *protocol.UsageSnapshot, reason string) error {
		b, e := json.Marshal(protocol.UsageMessage{Type: "usage_result", NodeID: m.NodeID, SessionID: m.SessionID, RequestID: m.RequestID, Snapshot: s, ErrorCode: reason})
		if e != nil {
			return e
		}
		return write(b)
	}
	if u.active != nil {
		return send(nil, "busy")
	}
	q := *m.Request
	if !q.Deadline.After(time.Now()) || q.Deadline.After(time.Now().Add(10*time.Second)) {
		return send(nil, "timed_out")
	}
	local, cancel := context.WithDeadline(ctx, q.Deadline)
	u.active = &q
	u.cancel = cancel
	u.wg.Add(1)
	go func() {
		defer u.wg.Done()
		defer cancel()
		snapshot, err := read(local, q)
		u.mu.Lock()
		u.active = nil
		u.cancel = nil
		u.mu.Unlock()
		if ctx.Err() != nil || local.Err() == context.Canceled {
			return
		}
		if local.Err() != nil {
			_ = send(nil, "timed_out")
		} else if err != nil || !snapshot.Matches(q) {
			_ = send(nil, "runtime_unavailable")
		} else {
			_ = send(&snapshot, "")
		}
	}()
	return nil
}
func (u *usageReader) close() {
	u.mu.Lock()
	if u.cancel != nil {
		u.cancel()
	}
	u.mu.Unlock()
	u.wg.Wait()
}
