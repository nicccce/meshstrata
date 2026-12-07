package control

import (
	"context"
	"encoding/json"
	"errors"
	"sync"
	"sync/atomic"
	"time"

	protocol "github.com/nicccce/meshstrata/internal/control"
	"github.com/nicccce/meshstrata/internal/logging"
)

// Each session can have at most one local read in progress. Log I/O never
// occupies the control connection's read loop or its durable task worker.
type logReader struct {
	active atomic.Bool
	wait   sync.WaitGroup
}

func (r *logReader) start(ctx context.Context, query protocol.LogMessage, read func(context.Context, int, int) (logging.TailResult, error), write func([]byte) error) error {
	reply := protocol.LogMessage{Type: "log_result", NodeID: query.NodeID, SessionID: query.SessionID, RequestID: query.RequestID}
	send := func() error {
		data, err := json.Marshal(reply)
		if err != nil {
			return err
		}
		return write(data)
	}
	if !r.active.CompareAndSwap(false, true) {
		reply.ErrorCode = "LOG_BUSY"
		return send()
	}
	r.wait.Add(1)
	go func() {
		defer r.wait.Done()
		defer r.active.Store(false)
		readCtx, cancel := context.WithTimeout(ctx, 5*time.Second)
		defer cancel()
		limits := *query.Limits
		tail, err := read(readCtx, limits.MaxLines, limits.MaxBytes)
		switch {
		case ctx.Err() != nil:
			return
		case errors.Is(readCtx.Err(), context.DeadlineExceeded):
			reply.ErrorCode = "LOG_TIMEOUT"
		case err != nil:
			reply.ErrorCode = "LOG_UNAVAILABLE"
		default:
			reply.Result = &tail
		}
		_ = send()
	}()
	return nil
}
