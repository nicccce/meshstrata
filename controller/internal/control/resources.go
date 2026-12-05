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

var (
	ErrResourceOffline     = errors.New("RESOURCE_OFFLINE")
	ErrResourceUnsupported = errors.New("RESOURCE_UNSUPPORTED")
	ErrResourceBusy        = errors.New("RESOURCE_BUSY")
	ErrResourceConflict    = errors.New("RESOURCE_REQUEST_CONFLICT")
	ErrResourceStale       = errors.New("RESOURCE_QUERY_STALE")
	ErrResourceRate        = errors.New("RESOURCE_RATE_LIMIT")
	ErrResourceCapacity    = errors.New("RESOURCE_CAPACITY")
)

type ResourceQuery struct {
	ID          domain.ID  `json:"id"`
	State       string     `json:"state"`
	WindowMS    int        `json:"window_ms"`
	RequestedAt time.Time  `json:"requested_at"`
	Deadline    time.Time  `json:"deadline"`
	CompletedAt *time.Time `json:"completed_at,omitempty"`
	ErrorCode   string     `json:"error_code,omitempty"`
}
type ResourceView struct {
	Contract   string                     `json:"contract"`
	NodeID     domain.ID                  `json:"node_id"`
	Connection string                     `json:"connection"`
	Capability string                     `json:"capability"`
	Query      *ResourceQuery             `json:"query"`
	Snapshot   *protocol.ResourceSnapshot `json:"snapshot"`
}
type resourceEntry struct {
	query         *ResourceQuery
	snapshot      *protocol.ResourceSnapshot
	session, wire domain.ID
	peer          *peer
	timer         *time.Timer
	touched       time.Time
	retired       []domain.ID // bounded cancellation tombstones and superseded IDs
}

func (e *resourceEntry) retire(id domain.ID) {
	for _, v := range e.retired {
		if v == id {
			return
		}
	}
	e.retired = append(e.retired, id)
	if len(e.retired) > 64 {
		e.retired = e.retired[len(e.retired)-64:]
	}
}
func (s *Server) resourcePeer(node domain.ID) *peer {
	s.mu.Lock()
	defer s.mu.Unlock()
	p := s.peers[node]
	if p == nil || !p.ready.Load() || p.ctx.Err() != nil {
		return nil
	}
	return p
}
func (s *Server) pruneResources(now time.Time) {
	for node, e := range s.resources {
		if e.query != nil && e.query.State == "pending" && !now.Before(e.query.Deadline) {
			s.finishResource(e, "timed_out", "RESOURCE_EXPIRED", now)
		}
		if (e.query == nil || e.query.State != "pending") && now.Sub(e.touched) > 10*time.Minute {
			delete(s.resources, node)
		}
	}
}
func (s *Server) viewResource(node domain.ID, p *peer, e *resourceEntry) ResourceView {
	v := ResourceView{Contract: "meshstrata.node.resources.v1", NodeID: node, Connection: "offline", Capability: "offline"}
	if p != nil {
		v.Connection = "online"
		v.Capability = "unsupported"
		if p.resources {
			v.Capability = "supported"
		}
	}
	if e != nil && e.query != nil {
		q := *e.query
		v.Query = &q
		v.Snapshot = e.snapshot
	}
	return v
}
func (s *Server) GetResources(node, id domain.ID) (ResourceView, error) {
	p := s.resourcePeer(node)
	s.resourceMu.Lock()
	defer s.resourceMu.Unlock()
	s.pruneResources(s.o.Now())
	e := s.resources[node]
	if id != "" && (e == nil || e.query == nil || e.query.ID != id) {
		return ResourceView{}, ErrResourceStale
	}
	return s.viewResource(node, p, e), nil
}
func (s *Server) QueryResources(ctx context.Context, node, id domain.ID, window int) (ResourceView, error) {
	if !node.Valid() || !id.Valid() || window < 250 || window > 5000 {
		return ResourceView{}, protocol.ErrResourceMessage
	}
	if err := ctx.Err(); err != nil {
		return ResourceView{}, err
	}
	p := s.resourcePeer(node)
	s.resourceMu.Lock()
	now := s.o.Now()
	s.pruneResources(now)
	if s.resources == nil {
		s.resources = map[domain.ID]*resourceEntry{}
	}
	e := s.resources[node]
	if e != nil {
		if e.query != nil && e.query.ID == id {
			if e.query.WindowMS != window {
				s.resourceMu.Unlock()
				return ResourceView{}, ErrResourceConflict
			}
			v := s.viewResource(node, p, e)
			s.resourceMu.Unlock()
			return v, nil
		}
		for _, old := range e.retired {
			if old == id {
				s.resourceMu.Unlock()
				return ResourceView{}, ErrResourceStale
			}
		}
		if e.query != nil && e.query.State == "pending" {
			s.resourceMu.Unlock()
			return ResourceView{}, ErrResourceBusy
		}
		if e.query != nil && now.Sub(e.query.RequestedAt) < 2*time.Second {
			s.resourceMu.Unlock()
			return ResourceView{}, ErrResourceRate
		}
	}
	if p == nil {
		s.resourceMu.Unlock()
		return ResourceView{}, ErrResourceOffline
	}
	if !p.resources {
		s.resourceMu.Unlock()
		return ResourceView{}, ErrResourceUnsupported
	}
	if _, err := s.o.Authenticator.Authenticate(ctx, p.cert); err != nil {
		s.resourceMu.Unlock()
		return ResourceView{}, ErrResourceOffline
	}
	active := 0
	for _, q := range s.resources {
		if q.query != nil && q.query.State == "pending" {
			active++
		}
	}
	if active >= 8 || e == nil && len(s.resources) >= 128 {
		s.resourceMu.Unlock()
		return ResourceView{}, ErrResourceCapacity
	}
	wire, err := domain.NewID("reswire")
	if err != nil {
		s.resourceMu.Unlock()
		return ResourceView{}, err
	}
	if e == nil {
		e = &resourceEntry{}
		s.resources[node] = e
	}
	if e.query != nil {
		e.retire(e.query.ID)
	}
	e.query = &ResourceQuery{ID: id, State: "pending", WindowMS: window, RequestedAt: now, Deadline: now.Add(10 * time.Second)}
	e.snapshot = nil
	e.session = p.session
	e.wire = wire
	e.peer = p
	e.touched = now
	entry := e
	e.timer = time.AfterFunc(10*time.Second, func() {
		s.resourceMu.Lock()
		current := s.resources[node]
		if current != entry || current.wire != wire || current.query.State != "pending" {
			s.resourceMu.Unlock()
			return
		}
		s.finishResource(current, "timed_out", "RESOURCE_EXPIRED", s.o.Now())
		s.resourceMu.Unlock()
		_ = s.sendResource(p, node, protocol.ResourceMessage{Type: "resource_cancel", CancelID: wire})
	})
	v := s.viewResource(node, p, e)
	s.resourceMu.Unlock()
	request := &protocol.ResourceRequest{ID: wire, WindowMS: window, Deadline: v.Query.Deadline}
	if err = s.sendResource(p, node, protocol.ResourceMessage{Type: "resource_query", Request: request}); err != nil {
		s.resourceMu.Lock()
		if s.resources[node] == entry && entry.wire == wire && entry.query.State == "pending" {
			s.finishResource(entry, "disconnected", "RESOURCE_OFFLINE", s.o.Now())
		}
		s.resourceMu.Unlock()
		return ResourceView{}, ErrResourceOffline
	}
	// A cancellation racing before send is retained and delivered after query too.
	s.resourceMu.Lock()
	cancelled := entry.wire == wire && entry.query.State != "pending"
	s.resourceMu.Unlock()
	if cancelled {
		_ = s.sendResource(p, node, protocol.ResourceMessage{Type: "resource_cancel", CancelID: wire})
	}
	return v, nil
}
func (s *Server) finishResource(e *resourceEntry, state, code string, now time.Time) {
	if e.timer != nil {
		e.timer.Stop()
		e.timer = nil
	}
	e.query.State = state
	e.query.ErrorCode = code
	e.query.CompletedAt = &now
	e.touched = now
}
func (s *Server) CancelResources(ctx context.Context, node, id domain.ID) (ResourceView, error) {
	if err := ctx.Err(); err != nil {
		return ResourceView{}, err
	}
	p := s.resourcePeer(node)
	s.resourceMu.Lock()
	s.pruneResources(s.o.Now())
	e := s.resources[node]
	if e == nil {
		if s.resources == nil {
			s.resources = map[domain.ID]*resourceEntry{}
		}
		if len(s.resources) < 128 {
			s.resources[node] = &resourceEntry{touched: s.o.Now(), retired: []domain.ID{id}}
		}
		s.resourceMu.Unlock()
		return ResourceView{}, ErrResourceStale
	}
	if e.query == nil || e.query.ID != id {
		e.retire(id)
		s.resourceMu.Unlock()
		return ResourceView{}, ErrResourceStale
	}
	wasPending := e.query.State == "pending"
	if wasPending {
		s.finishResource(e, "cancelled", "RESOURCE_CANCELLED", s.o.Now())
	}
	v := s.viewResource(node, p, e)
	wire, peer := e.wire, e.peer
	s.resourceMu.Unlock()
	if wasPending {
		_ = s.sendResource(peer, node, protocol.ResourceMessage{Type: "resource_cancel", CancelID: wire})
	}
	return v, nil
}
func (s *Server) recordResource(p *peer, node domain.ID, result protocol.ResourceResult) {
	s.resourceMu.Lock()
	defer s.resourceMu.Unlock()
	e := s.resources[node]
	now := s.o.Now()
	if e == nil || e.query == nil || e.query.State != "pending" || e.session != p.session || e.wire != result.ID || !s.current(node, p) {
		return
	}
	if !now.Before(e.query.Deadline) {
		s.finishResource(e, "timed_out", "RESOURCE_EXPIRED", now)
		return
	}
	if result.Snapshot == nil {
		state := "failed"
		if result.ErrorCode == "RESOURCE_EXPIRED" {
			state = "timed_out"
		}
		if result.ErrorCode == "RESOURCE_CANCELLED" {
			state = "cancelled"
		}
		s.finishResource(e, state, result.ErrorCode, now)
		return
	}
	if !result.Snapshot.Valid() || result.Snapshot.Interval.ElapsedMS < float64(e.query.WindowMS) {
		s.finishResource(e, "failed", "RESOURCE_UNAVAILABLE", now)
		return
	}
	e.snapshot = result.Snapshot
	s.finishResource(e, "completed", "", now)
}
func (s *Server) resourceDisconnected(node, session domain.ID) {
	s.resourceMu.Lock()
	defer s.resourceMu.Unlock()
	e := s.resources[node]
	if e != nil && e.query != nil && e.query.State == "pending" && e.session == session {
		s.finishResource(e, "disconnected", "RESOURCE_OFFLINE", s.o.Now())
	}
}
func (s *Server) sendResource(p *peer, node domain.ID, v protocol.ResourceMessage) error {
	if p == nil || !p.resources || p.ctx.Err() != nil {
		return ErrResourceOffline
	}
	id, err := domain.NewID("msg")
	if err != nil {
		return err
	}
	v.Version = 1
	v.MessageID = id
	v.NodeID = node
	v.SessionID = p.session
	v.SentAt = s.o.Now()
	if v.Validate(node) != nil {
		return protocol.ErrResourceMessage
	}
	b, err := json.Marshal(v)
	if err != nil || len(b) > protocol.MaxMessageBytes {
		return protocol.ErrResourceMessage
	}
	p.write.Lock()
	defer p.write.Unlock()
	_ = p.conn.SetWriteDeadline(time.Now().Add(s.o.WriteTimeout))
	return p.conn.WriteMessage(websocket.TextMessage, b)
}
