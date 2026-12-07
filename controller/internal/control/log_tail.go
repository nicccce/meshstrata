package control

import (
	"context"
	"encoding/json"
	"errors"
	"time"

	"github.com/gorilla/websocket"
	protocol "github.com/nicccce/meshstrata/internal/control"
	"github.com/nicccce/meshstrata/internal/domain"
	"github.com/nicccce/meshstrata/internal/logging"
)

var (
	ErrLogOffline     = errors.New("LOG_OFFLINE")
	ErrLogUnsupported = errors.New("LOG_UNSUPPORTED")
	ErrLogBusy        = errors.New("LOG_BUSY")
	ErrLogUnavailable = errors.New("LOG_UNAVAILABLE")
)

type pendingLogTail struct {
	id     domain.ID
	result chan protocol.LogMessage
}

func (p *peer) finishLogTail(m protocol.LogMessage) {
	p.logMu.Lock()
	defer p.logMu.Unlock()
	// A late or duplicate response has no consumer. It must never wake the
	// next HTTP request, even for the same node.
	if q := p.logQuery; q != nil && q.id == m.RequestID {
		select {
		case q.result <- m:
		default:
		}
	}
}

func (s *Server) ReadLogTail(ctx context.Context, node domain.ID, limits protocol.LogLimits) (logging.TailResult, error) {
	var empty logging.TailResult
	if !node.Valid() || !limits.Valid() {
		return empty, protocol.ErrLogMessage
	}
	ctx, cancel := context.WithTimeout(ctx, 5*time.Second)
	defer cancel()
	p := s.resourcePeer(node)
	if p == nil {
		return empty, ErrLogOffline
	}
	if !p.logs {
		return empty, ErrLogUnsupported
	}
	if _, err := s.o.Authenticator.Authenticate(ctx, p.cert); err != nil {
		return empty, ErrLogOffline
	}
	id, err := domain.NewID("logq")
	if err != nil {
		return empty, err
	}
	q := &pendingLogTail{id: id, result: make(chan protocol.LogMessage, 1)}
	p.logMu.Lock()
	if p.logQuery != nil {
		p.logMu.Unlock()
		return empty, ErrLogBusy
	}
	p.logQuery = q
	p.logMu.Unlock()
	defer func() {
		p.logMu.Lock()
		p.logQuery = nil
		p.logMu.Unlock()
	}()
	req := protocol.LogMessage{Type: "log_query", NodeID: node, SessionID: p.session, RequestID: id, Limits: &limits}
	data, err := json.Marshal(req)
	if err != nil {
		return empty, err
	}
	if err := ctx.Err(); err != nil {
		return empty, err
	}
	if !p.write.TryLock() {
		return empty, ErrLogBusy
	}
	deadline, _ := ctx.Deadline()
	_ = p.conn.SetWriteDeadline(deadline)
	err = p.conn.WriteMessage(websocket.TextMessage, data)
	p.write.Unlock()
	if err != nil {
		return empty, ErrLogOffline
	}
	select {
	case <-ctx.Done():
		return empty, ctx.Err()
	case <-p.ctx.Done():
		return empty, ErrLogOffline
	case response := <-q.result:
		if err := ctx.Err(); err != nil {
			return empty, err
		}
		if !s.current(node, p) {
			return empty, ErrLogOffline
		}
		switch response.ErrorCode {
		case "LOG_BUSY":
			return empty, ErrLogBusy
		case "LOG_TIMEOUT":
			return empty, context.DeadlineExceeded
		case "LOG_UNAVAILABLE":
			return empty, ErrLogUnavailable
		}
		if limits.CheckResult(response.Result) != nil {
			return empty, ErrLogUnavailable
		}
		return *response.Result, nil
	}
}
