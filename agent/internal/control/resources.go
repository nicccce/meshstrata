package control

import (
	"context"
	"encoding/json"
	"errors"
	"sync"
	"time"

	protocol "github.com/nicccce/meshstrata/internal/control"
	"github.com/nicccce/meshstrata/internal/domain"
)

type resourceCollector struct {
	ctx           context.Context
	node, session domain.ID
	collect       func(context.Context, protocol.ResourceRequest) (protocol.ResourceSnapshot, error)
	now           func() time.Time
	write         func([]byte) error
	mu            sync.Mutex
	active        *protocol.ResourceRequest
	cancel        context.CancelFunc
	last          *protocol.ResourceRequest
	wg            sync.WaitGroup
}

func newResourceCollector(ctx context.Context, node, session domain.ID, collect func(context.Context, protocol.ResourceRequest) (protocol.ResourceSnapshot, error), now func() time.Time, write func([]byte) error) *resourceCollector {
	return &resourceCollector{ctx: ctx, node: node, session: session, collect: collect, now: now, write: write}
}
func (c *resourceCollector) close() {
	c.mu.Lock()
	if c.cancel != nil {
		c.cancel()
	}
	c.mu.Unlock()
	c.wg.Wait()
}
func (c *resourceCollector) send(result protocol.ResourceResult) error {
	id, err := domain.NewID("msg")
	if err != nil {
		return err
	}
	m := protocol.ResourceMessage{Version: 1, Type: "resource_result", MessageID: id, NodeID: c.node, SessionID: c.session, SentAt: c.now(), Result: &result}
	if m.Validate(c.node) != nil {
		return ErrUnavailable
	}
	b, err := json.Marshal(m)
	if err != nil {
		return err
	}
	return c.write(b)
}
func (c *resourceCollector) receive(data []byte) error {
	v, err := protocol.DecodeResource(data, c.node)
	if err != nil || v.SessionID != c.session {
		return ErrUnavailable
	}
	c.mu.Lock()
	defer c.mu.Unlock()
	if v.Type == "resource_cancel" {
		if c.active != nil && c.active.ID == v.CancelID {
			c.cancel()
		}
		return nil
	}
	if v.Type != "resource_query" {
		return ErrUnavailable
	}
	q := *v.Request
	if c.active != nil {
		if c.active.ID == q.ID {
			if *c.active != q {
				return ErrUnavailable
			}
			return nil
		}
		return c.send(protocol.ResourceResult{ID: q.ID, ErrorCode: "RESOURCE_BUSY"})
	}
	if c.last != nil && c.last.ID == q.ID {
		return c.send(protocol.ResourceResult{ID: q.ID, ErrorCode: "RESOURCE_EXPIRED"})
	}
	ctx, cancel := context.WithDeadline(c.ctx, q.Deadline)
	c.active, c.cancel = &q, cancel
	c.wg.Add(1)
	go func() {
		defer c.wg.Done()
		defer cancel()
		var result protocol.ResourceResult
		result.ID = q.ID
		var snapshot protocol.ResourceSnapshot
		var err error
		if ctx.Err() != nil {
			err = ctx.Err()
		} else {
			snapshot, err = c.collect(ctx, q)
		}
		if ctx.Err() != nil {
			err = ctx.Err()
		}
		if err != nil || !snapshot.Valid() {
			result.ErrorCode = "RESOURCE_UNAVAILABLE"
			if errors.Is(err, context.Canceled) {
				result.ErrorCode = "RESOURCE_CANCELLED"
			}
			if errors.Is(err, context.DeadlineExceeded) {
				result.ErrorCode = "RESOURCE_EXPIRED"
			}
		} else {
			result.Snapshot = &snapshot
		}
		c.mu.Lock()
		c.active, c.cancel, c.last = nil, nil, &q
		c.mu.Unlock()
		if c.ctx.Err() == nil {
			_ = c.send(result)
		}
	}()
	return nil
}
