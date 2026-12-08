package logpolicy

import (
	"context"
	"errors"
	channel "github.com/nicccce/meshstrata/controller/internal/control"
	"github.com/nicccce/meshstrata/internal/domain"
	"github.com/nicccce/meshstrata/internal/logging"
	"time"
)

func (s *Service) Node(ctx context.Context, node domain.ID) (NodeView, error) {
	if !node.Valid() {
		return NodeView{}, problem("INVALID_ARGUMENT")
	}
	if _, e := s.GetNode(ctx, node); e != nil {
		return NodeView{}, e
	}
	desired, cmd, e := s.desired(ctx)
	if e != nil {
		return NodeView{}, e
	}
	peer := s.Channel.PolicyPeer(node)
	v := NodeView{Contract: "meshstrata.node.log-policy.v1", NodeID: node, Connection: "offline", Capability: "offline", State: "offline", DesiredRevision: desired.Revision, Configured: desired.Configured, ErrorCode: "LOG_POLICY_OFFLINE"}
	s.mu.Lock()
	record := s.nodes[node]
	if record != nil {
		v.Actual = record.report
	}
	s.mu.Unlock()
	if peer.SessionID == "" {
		return v, nil
	}
	v.Connection = "online"
	v.Capability = "unsupported"
	v.State = "unsupported"
	v.ErrorCode = "LOG_POLICY_UNSUPPORTED"
	if !peer.Supported {
		return v, nil
	}
	v.Capability = "supported"
	v.State = "pending"
	v.ErrorCode = ""
	if record == nil {
		return v, nil
	}
	s.mu.Lock()
	copy := *record
	s.mu.Unlock()
	v.Actual = copy.report
	if copy.session != peer.SessionID {
		return v, nil
	}
	if copy.code != "" {
		v.State = "unavailable"
		v.ErrorCode = copy.code
		return v, nil
	}
	if copy.report != nil && copy.report.Logging.State != "ready" {
		v.State = "degraded"
		return v, nil
	}
	if matches(cmd, copy.report) {
		// An active report from before the deadline is stale at expiry. Wait for
		// the local component's own base-level report, never infer confirmation.
		if copy.report.DebugUntil != nil && !s.Now().Before(*copy.report.DebugUntil) && copy.report.DebugState == "active" {
			return v, nil
		}
		v.State = "confirmed"
	}
	return v, nil
}
func (s *Service) syncNode(ctx context.Context, node domain.ID, cmd *logging.ManagedPolicy, revision int64, configured bool, force bool) error {
	peer := s.Channel.PolicyPeer(node)
	if peer.SessionID == "" {
		return channel.ErrLogPolicyOffline
	}
	s.mu.Lock()
	rec := s.nodes[node]
	if rec == nil {
		if len(s.nodes) >= 128 {
			for key, old := range s.nodes {
				if !old.busy {
					delete(s.nodes, key)
					break
				}
			}
		}
		if len(s.nodes) >= 128 {
			s.mu.Unlock()
			return channel.ErrLogPolicyBusy
		}
		rec = &nodeRecord{}
		s.nodes[node] = rec
	}
	if rec.busy {
		s.mu.Unlock()
		return channel.ErrLogPolicyBusy
	}
	due := rec.session != peer.SessionID || rec.desiredRevision != revision || rec.configured != configured || rec.report == nil || rec.code != ""
	if rec.report != nil && rec.report.DebugUntil != nil && !s.Now().Before(*rec.report.DebugUntil) && rec.report.DebugState == "active" {
		due = true
	}
	if !force && (!due || rec.session == peer.SessionID && rec.desiredRevision == revision && s.Now().Before(rec.next)) {
		s.mu.Unlock()
		return nil
	}
	select {
	case s.slots <- struct{}{}:
	default:
		s.mu.Unlock()
		return channel.ErrLogPolicyBusy
	}
	rec.busy = true
	s.mu.Unlock()
	defer func() { <-s.slots; s.mu.Lock(); rec.busy = false; s.mu.Unlock() }()
	report, session, err := s.Channel.ReadLogPolicy(ctx, node, cmd)
	// A report is retained only for exactly the authenticated connection used by
	// this call. It cannot confirm a newer session or a different desired revision.
	s.mu.Lock()
	defer s.mu.Unlock()
	rec.session = session
	rec.desiredRevision = revision
	rec.configured = configured
	if err != nil {
		if report.Valid() {
			rec.report = &report
		}
		rec.code = "LOG_POLICY_UNAVAILABLE"
		switch {
		case errors.Is(err, channel.ErrLogPolicyUnsupported):
			rec.code = "LOG_POLICY_UNSUPPORTED"
		case errors.Is(err, channel.ErrLogPolicyConflict):
			rec.code = "LOG_POLICY_CONFLICT"
		case errors.Is(err, channel.ErrLogPolicyOffline):
			rec.code = "LOG_POLICY_OFFLINE"
		case errors.Is(err, channel.ErrLogPolicyBusy):
			rec.code = "LOG_POLICY_BUSY"
		case errors.Is(err, context.DeadlineExceeded):
			rec.code = "LOG_POLICY_TIMEOUT"
		}
		rec.failures++
		if rec.failures > 6 {
			rec.failures = 6
		}
		rec.next = s.Now().Add(time.Duration(1<<rec.failures) * time.Second)
		if errors.Is(err, channel.ErrLogPolicyUnsupported) {
			rec.next = s.Now().Add(time.Minute)
		}
		return err
	}
	rec.report = &report
	rec.code = ""
	rec.failures = 0
	rec.next = time.Time{}
	if !matches(cmd, &report) {
		rec.next = s.Now().Add(30 * time.Second)
		rec.code = "LOG_POLICY_UNCONFIRMED"
	}
	return nil
}
func (s *Service) Refresh(ctx context.Context, node domain.ID) (NodeView, error) {
	if !node.Valid() {
		return NodeView{}, problem("INVALID_ARGUMENT")
	}
	if _, e := s.GetNode(ctx, node); e != nil {
		return NodeView{}, e
	}
	v, cmd, e := s.desired(ctx)
	if e != nil {
		return NodeView{}, e
	}
	if e = s.syncNode(ctx, node, cmd, v.Revision, v.Configured, true); e != nil {
		return NodeView{}, e
	}
	return s.Node(ctx, node)
}
func (s *Service) Run(ctx context.Context) error {
	var after domain.ID
	tick := time.NewTicker(time.Second)
	defer tick.Stop()
	for {
		v, cmd, err := s.desired(ctx)
		if err == nil {
			_ = s.controller(v, cmd, true)
			peers := s.Channel.PolicyPeers(after, 8)
			if len(peers) == 0 {
				after = ""
			}
			for _, peer := range peers {
				if ctx.Err() != nil {
					return nil
				}
				after = peer.NodeID
				_ = s.syncNode(ctx, peer.NodeID, cmd, v.Revision, v.Configured, false)
			}
		}
		select {
		case <-ctx.Done():
			return nil
		case <-tick.C:
		}
	}
}
