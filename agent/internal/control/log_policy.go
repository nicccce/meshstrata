package control

import (
	"context"
	"encoding/json"
	"errors"
	protocol "github.com/nicccce/meshstrata/internal/control"
	"github.com/nicccce/meshstrata/internal/logging"
	"sync"
	"sync/atomic"
	"time"
)

type logPolicyReader struct {
	active atomic.Bool
	wg     sync.WaitGroup
}

func (p *logPolicyReader) start(ctx context.Context, q protocol.LogPolicyMessage, apply func(context.Context, *logging.ManagedPolicy) (logging.PolicyReport, error), write func([]byte) error) error {
	reply := protocol.LogPolicyMessage{Type: "log_policy_report", NodeID: q.NodeID, SessionID: q.SessionID, RequestID: q.RequestID}
	send := func() error {
		raw, e := json.Marshal(reply)
		if e != nil {
			return e
		}
		return write(raw)
	}
	if !p.active.CompareAndSwap(false, true) {
		reply.ErrorCode = "LOG_POLICY_BUSY"
		return send()
	}
	p.wg.Add(1)
	go func() {
		defer p.wg.Done()
		defer p.active.Store(false)
		if q.Deadline == nil || !q.Deadline.After(time.Now()) || q.Deadline.After(time.Now().Add(5*time.Second)) {
			reply.ErrorCode = "LOG_POLICY_TIMEOUT"
		} else {
			local, cancel := context.WithDeadline(ctx, *q.Deadline)
			defer cancel()
			report, err := apply(local, q.Desired)
			if err != nil {
				if report.Valid() {
					reply.Report = &report
				}
				reply.ErrorCode = "LOG_POLICY_UNAVAILABLE"
				if errors.Is(err, logging.ErrPolicyConflict) {
					reply.ErrorCode = "LOG_POLICY_CONFLICT"
				}
			} else if local.Err() != nil {
				reply.ErrorCode = "LOG_POLICY_TIMEOUT"
			} else if report.Valid() {
				reply.Report = &report
			} else {
				reply.ErrorCode = "LOG_POLICY_UNAVAILABLE"
			}
		}
		if ctx.Err() == nil {
			_ = send()
		}
	}()
	return nil
}
