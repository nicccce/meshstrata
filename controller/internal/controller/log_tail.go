package controller

import (
	"context"
	"encoding/json"
	"errors"
	"io"
	"net/http"

	channel "github.com/nicccce/meshstrata/controller/internal/control"
	"github.com/nicccce/meshstrata/internal/adminauth"
	protocol "github.com/nicccce/meshstrata/internal/control"
	"github.com/nicccce/meshstrata/internal/domain"
	"github.com/nicccce/meshstrata/internal/httpx"
	"github.com/nicccce/meshstrata/internal/logging"
)

type logTailSource interface {
	ReadLogTail(context.Context, domain.ID, protocol.LogLimits) (logging.TailResult, error)
}

func logTailRoute(mux *http.ServeMux, guard adminauth.Guard, source logTailSource, getNode func(context.Context, domain.ID) (domain.Node, error)) {
	mux.Handle("POST /api/v1/nodes/{node_id}/logs/tail", guard.Write(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Referrer-Policy", "no-referrer")
		node := domain.ID(r.PathValue("node_id"))
		if !node.Valid() || r.URL.RawQuery != "" || r.URL.ForceQuery || r.Header.Get("Content-Type") != "application/json" {
			httpx.Error(w, 400, "INVALID_ARGUMENT")
			return
		}
		body, err := io.ReadAll(http.MaxBytesReader(w, r.Body, 256))
		var keys map[string]json.RawMessage
		var limits protocol.LogLimits
		if err != nil || !protocol.UniqueJSON(body) || json.Unmarshal(body, &keys) != nil || len(keys) != 2 || keys["max_lines"] == nil || keys["max_bytes"] == nil || json.Unmarshal(body, &limits) != nil || !limits.Valid() {
			httpx.Error(w, 400, "INVALID_ARGUMENT")
			return
		}
		if _, err = getNode(r.Context(), node); err != nil {
			resourceError(w, err)
			return
		}
		tail, err := source.ReadLogTail(r.Context(), node, limits)
		if err != nil {
			switch {
			case errors.Is(err, channel.ErrLogOffline):
				httpx.Error(w, 409, "LOG_OFFLINE")
			case errors.Is(err, channel.ErrLogUnsupported):
				httpx.Error(w, 501, "LOG_UNSUPPORTED")
			case errors.Is(err, channel.ErrLogBusy):
				httpx.Error(w, 409, "LOG_BUSY")
			case errors.Is(err, context.DeadlineExceeded):
				httpx.Error(w, 504, "LOG_TIMEOUT")
			case errors.Is(err, context.Canceled):
				httpx.Error(w, 409, "CANCELLED")
			default:
				httpx.Error(w, 503, "LOG_UNAVAILABLE")
			}
			return
		}
		httpx.JSON(w, 200, struct {
			Contract string    `json:"contract"`
			NodeID   domain.ID `json:"node_id"`
			logging.TailResult
		}{"meshstrata.node.logs.v1", node, tail})
	})))
}
