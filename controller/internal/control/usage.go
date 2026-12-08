package control

import (
	"context"
	"encoding/json"
	"errors"
	"time"

	"github.com/gorilla/websocket"
	protocol "github.com/nicccce/meshstrata/internal/control"
	"github.com/nicccce/meshstrata/internal/domain"
)

var ErrUsageOffline = errors.New("offline")
var ErrUsageUnsupported = errors.New("unsupported")
var ErrUsageBusy = errors.New("busy")
var ErrUsageUnavailable = errors.New("runtime_unavailable")
var ErrUsageCapacity = errors.New("capacity")

type pendingUsage struct {
	id     domain.ID
	result chan protocol.UsageMessage
}

func (p *peer) finishUsage(m protocol.UsageMessage) {
	p.usageMu.Lock()
	defer p.usageMu.Unlock()
	if p.usageQuery != nil && p.usageQuery.id == m.RequestID {
		select {
		case p.usageQuery.result <- m:
		default:
		}
	}
}
func (s *Server) ReadUsage(ctx context.Context, node domain.ID, entries []protocol.UsageIdentity) (protocol.UsageSnapshot, error) {
	var empty protocol.UsageSnapshot
	if len(entries) == 0 || len(entries) > protocol.UsageMaxEntries {
		return empty, protocol.ErrUsageMessage
	}
	if s.usageActive.Add(1) > 8 {
		s.usageActive.Add(-1)
		return empty, ErrUsageCapacity
	}
	defer s.usageActive.Add(-1)
	ctx, cancel := context.WithTimeout(ctx, 8*time.Second)
	defer cancel()
	p := s.resourcePeer(node)
	if p == nil {
		return empty, ErrUsageOffline
	}
	if !p.usage {
		return empty, ErrUsageUnsupported
	}
	if _, err := s.o.Authenticator.Authenticate(ctx, p.cert); err != nil {
		return empty, ErrUsageOffline
	}
	id, err := domain.NewID("usagewire")
	if err != nil {
		return empty, err
	}
	deadline, _ := ctx.Deadline()
	req := protocol.UsageRequest{ID: id, Deadline: deadline, Entries: entries}
	if !req.Valid() {
		return empty, protocol.ErrUsageMessage
	}
	q := &pendingUsage{id: id, result: make(chan protocol.UsageMessage, 1)}
	p.usageMu.Lock()
	if p.usageQuery != nil {
		p.usageMu.Unlock()
		return empty, ErrUsageBusy
	}
	p.usageQuery = q
	p.usageMu.Unlock()
	defer func() { p.usageMu.Lock(); p.usageQuery = nil; p.usageMu.Unlock() }()
	send := func(m protocol.UsageMessage) error {
		data, err := json.Marshal(m)
		if err != nil {
			return err
		}
		if !p.write.TryLock() {
			return ErrUsageBusy
		}
		defer p.write.Unlock()
		_ = p.conn.SetWriteDeadline(deadline)
		return p.conn.WriteMessage(websocket.TextMessage, data)
	}
	if err := ctx.Err(); err != nil {
		return empty, err
	}
	if err = send(protocol.UsageMessage{Type: "usage_query", NodeID: node, SessionID: p.session, RequestID: id, Request: &req}); err != nil {
		if errors.Is(err, ErrUsageBusy) {
			return empty, ErrUsageBusy
		}
		return empty, ErrUsageOffline
	}
	select {
	case <-ctx.Done():
		// A cancel never waits for the writer. Agent also has the absolute deadline.
		deadline = time.Now().Add(100 * time.Millisecond)
		_ = send(protocol.UsageMessage{Type: "usage_cancel", NodeID: node, SessionID: p.session, RequestID: id})
		return empty, ctx.Err()
	case <-p.ctx.Done():
		return empty, ErrUsageOffline
	case m := <-q.result:
		if err := ctx.Err(); err != nil {
			return empty, err
		}
		if !s.current(node, p) {
			return empty, ErrUsageOffline
		}
		if _, err := s.o.Authenticator.Authenticate(ctx, p.cert); err != nil {
			return empty, ErrUsageOffline
		}
		if m.ErrorCode == "busy" {
			return empty, ErrUsageBusy
		}
		if m.ErrorCode == "timed_out" {
			return empty, context.DeadlineExceeded
		}
		if m.Snapshot == nil || !m.Snapshot.Matches(req) {
			return empty, ErrUsageUnavailable
		}
		return *m.Snapshot, nil
	}
}
