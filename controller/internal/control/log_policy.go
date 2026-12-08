package control

import (
	"context"
	"encoding/json"
	"errors"
	"github.com/gorilla/websocket"
	protocol "github.com/nicccce/meshstrata/internal/control"
	"github.com/nicccce/meshstrata/internal/domain"
	"github.com/nicccce/meshstrata/internal/logging"
	"sort"
	"time"
)

var ErrLogPolicyOffline = errors.New("LOG_POLICY_OFFLINE")
var ErrLogPolicyUnsupported = errors.New("LOG_POLICY_UNSUPPORTED")
var ErrLogPolicyBusy = errors.New("LOG_POLICY_BUSY")
var ErrLogPolicyUnavailable = errors.New("LOG_POLICY_UNAVAILABLE")
var ErrLogPolicyConflict = errors.New("LOG_POLICY_CONFLICT")

type pendingLogPolicy struct {
	id     domain.ID
	result chan protocol.LogPolicyMessage
}
type PolicyPeer struct {
	NodeID    domain.ID
	SessionID domain.ID
	Supported bool
}

func (s *Server) PolicyPeer(node domain.ID) PolicyPeer {
	p := s.resourcePeer(node)
	if p == nil {
		return PolicyPeer{NodeID: node}
	}
	return PolicyPeer{node, p.session, p.logPolicy}
}
func (s *Server) PolicyPeers(after domain.ID, limit int) []PolicyPeer {
	if limit < 1 || limit > 8 {
		limit = 8
	}
	s.mu.Lock()
	defer s.mu.Unlock()
	out := []PolicyPeer{}
	for node, p := range s.peers {
		if node > after && p.ready.Load() && p.ctx.Err() == nil {
			out = append(out, PolicyPeer{node, p.session, p.logPolicy})
		}
	}
	sort.Slice(out, func(i, j int) bool { return out[i].NodeID < out[j].NodeID })
	if len(out) > limit {
		out = out[:limit]
	}
	return out
}
func (p *peer) finishPolicy(m protocol.LogPolicyMessage) {
	p.policyMu.Lock()
	defer p.policyMu.Unlock()
	if p.policyQuery != nil && p.policyQuery.id == m.RequestID {
		select {
		case p.policyQuery.result <- m:
		default:
		}
	}
}
func (s *Server) ReadLogPolicy(ctx context.Context, node domain.ID, desired *logging.ManagedPolicy) (logging.PolicyReport, domain.ID, error) {
	var empty logging.PolicyReport
	ctx, cancel := context.WithTimeout(ctx, 5*time.Second)
	defer cancel()
	p := s.resourcePeer(node)
	if p == nil {
		return empty, "", ErrLogPolicyOffline
	}
	if !p.logPolicy {
		return empty, p.session, ErrLogPolicyUnsupported
	}
	if desired != nil && !desired.Valid() {
		return empty, p.session, protocol.ErrLogPolicyMessage
	}
	if _, e := s.o.Authenticator.Authenticate(ctx, p.cert); e != nil {
		return empty, p.session, ErrLogPolicyOffline
	}
	id, e := domain.NewID("logpolicy")
	if e != nil {
		return empty, p.session, e
	}
	q := &pendingLogPolicy{id, make(chan protocol.LogPolicyMessage, 1)}
	p.policyMu.Lock()
	if p.policyQuery != nil {
		p.policyMu.Unlock()
		return empty, p.session, ErrLogPolicyBusy
	}
	p.policyQuery = q
	p.policyMu.Unlock()
	defer func() { p.policyMu.Lock(); p.policyQuery = nil; p.policyMu.Unlock() }()
	deadline, _ := ctx.Deadline()
	m := protocol.LogPolicyMessage{Type: "log_policy_query", NodeID: node, SessionID: p.session, RequestID: id, Deadline: &deadline, Desired: desired}
	raw, _ := json.Marshal(m)
	if err := ctx.Err(); err != nil {
		return empty, p.session, err
	}
	if !p.write.TryLock() {
		return empty, p.session, ErrLogPolicyBusy
	}
	_ = p.conn.SetWriteDeadline(deadline)
	e = p.conn.WriteMessage(websocket.TextMessage, raw)
	p.write.Unlock()
	if e != nil {
		return empty, p.session, ErrLogPolicyOffline
	}
	select {
	case <-ctx.Done():
		return empty, p.session, ctx.Err()
	case <-p.ctx.Done():
		return empty, p.session, ErrLogPolicyOffline
	case response := <-q.result:
		if e := ctx.Err(); e != nil {
			return empty, p.session, e
		}
		if !s.current(node, p) {
			return empty, p.session, ErrLogPolicyOffline
		}
		if _, e := s.o.Authenticator.Authenticate(ctx, p.cert); e != nil {
			return empty, p.session, ErrLogPolicyOffline
		}
		switch response.ErrorCode {
		case "LOG_POLICY_BUSY":
			return empty, p.session, ErrLogPolicyBusy
		case "LOG_POLICY_TIMEOUT":
			return empty, p.session, context.DeadlineExceeded
		case "LOG_POLICY_CONFLICT":
			if response.Report != nil && response.Report.Valid() {
				return *response.Report, p.session, ErrLogPolicyConflict
			}
			return empty, p.session, ErrLogPolicyConflict
		case "LOG_POLICY_UNAVAILABLE":
			if response.Report != nil && response.Report.Valid() {
				return *response.Report, p.session, ErrLogPolicyUnavailable
			}
			return empty, p.session, ErrLogPolicyUnavailable
		}
		if response.Report == nil || !response.Report.Valid() {
			return empty, p.session, ErrLogPolicyUnavailable
		}
		return *response.Report, p.session, nil
	}
}
