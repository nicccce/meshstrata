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
)

func resourceError(w http.ResponseWriter, err error) {
	status, code := 500, "INTERNAL_ERROR"
	switch {
	case errors.Is(err, channel.ErrResourceOffline):
		status, code = 409, "RESOURCE_OFFLINE"
	case errors.Is(err, channel.ErrResourceUnsupported):
		status, code = 501, "RESOURCE_UNSUPPORTED"
	case errors.Is(err, channel.ErrResourceBusy):
		status, code = 409, "RESOURCE_BUSY"
	case errors.Is(err, channel.ErrResourceConflict):
		status, code = 409, "RESOURCE_REQUEST_CONFLICT"
	case errors.Is(err, channel.ErrResourceStale):
		status, code = 409, "RESOURCE_QUERY_STALE"
	case errors.Is(err, channel.ErrResourceRate):
		status, code = 429, "RESOURCE_RATE_LIMIT"
		w.Header().Set("Retry-After", "2")
	case errors.Is(err, channel.ErrResourceCapacity):
		status, code = 503, "RESOURCE_CAPACITY"
		w.Header().Set("Retry-After", "1")
	case errors.Is(err, protocol.ErrResourceMessage):
		status, code = 400, "INVALID_ARGUMENT"
	case errors.Is(err, context.Canceled):
		status, code = 409, "CANCELLED"
	case errors.Is(err, context.DeadlineExceeded):
		status, code = 409, "TASK_EXPIRED"
	default:
		var p *domain.Problem
		if errors.As(err, &p) {
			switch p.Code {
			case domain.NotFound:
				status, code = 404, "NOT_FOUND"
			case domain.InvalidArgument:
				status, code = 400, "INVALID_ARGUMENT"
			case domain.Forbidden:
				status, code = 403, "FORBIDDEN"
			}
		}
	}
	httpx.Error(w, status, code)
}

func resourceRoutes(mux *http.ServeMux, guard adminauth.Guard, ch *channel.Server, getNode func(context.Context, domain.ID) (domain.Node, error)) {
	bind := func(fn http.HandlerFunc) http.HandlerFunc {
		return func(w http.ResponseWriter, r *http.Request) {
			w.Header().Set("Referrer-Policy", "no-referrer")
			node := domain.ID(r.PathValue("node_id"))
			if !node.Valid() {
				resourceError(w, protocol.ErrResourceMessage)
				return
			}
			if _, err := getNode(r.Context(), node); err != nil {
				resourceError(w, err)
				return
			}
			fn(w, r)
		}
	}
	mux.Handle("GET /api/v1/nodes/{node_id}/resources", guard.Read(bind(func(w http.ResponseWriter, r *http.Request) {
		q := r.URL.Query()
		id := domain.ID(q.Get("request_id"))
		if r.URL.ForceQuery || r.URL.RawQuery != "" && (len(q) != 1 || len(q["request_id"]) != 1 || !id.Valid()) {
			resourceError(w, protocol.ErrResourceMessage)
			return
		}
		v, err := ch.GetResources(domain.ID(r.PathValue("node_id")), id)
		if err != nil {
			resourceError(w, err)
			return
		}
		httpx.JSON(w, 200, v)
	})))
	mux.Handle("POST /api/v1/nodes/{node_id}/resources/query", guard.Write(bind(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.RawQuery != "" || r.URL.ForceQuery || r.Header.Get("Content-Type") != "application/json" {
			resourceError(w, protocol.ErrResourceMessage)
			return
		}
		raw, err := io.ReadAll(http.MaxBytesReader(w, r.Body, 4096))
		if err != nil || !protocol.UniqueJSON(raw) {
			resourceError(w, protocol.ErrResourceMessage)
			return
		}
		var in struct {
			ID     domain.ID `json:"request_id"`
			Window *int      `json:"window_ms"`
		}
		if err = json.Unmarshal(raw, &in); err != nil {
			resourceError(w, protocol.ErrResourceMessage)
			return
		}
		var keys map[string]json.RawMessage
		if json.Unmarshal(raw, &keys) != nil {
			resourceError(w, protocol.ErrResourceMessage)
			return
		}
		for key := range keys {
			if key != "request_id" && key != "window_ms" {
				resourceError(w, protocol.ErrResourceMessage)
				return
			}
		}
		window := 1000
		if in.Window != nil {
			window = *in.Window
		} else if _, ok := keys["window_ms"]; ok {
			resourceError(w, protocol.ErrResourceMessage)
			return
		}
		v, err := ch.QueryResources(r.Context(), domain.ID(r.PathValue("node_id")), in.ID, window)
		if err != nil {
			resourceError(w, err)
			return
		}
		httpx.JSON(w, 202, v)
	})))
	mux.Handle("DELETE /api/v1/nodes/{node_id}/resources/queries/{request_id}", guard.Write(bind(func(w http.ResponseWriter, r *http.Request) {
		id := domain.ID(r.PathValue("request_id"))
		if !id.Valid() || r.URL.RawQuery != "" || r.URL.ForceQuery || r.ContentLength > 0 {
			resourceError(w, protocol.ErrResourceMessage)
			return
		}
		v, err := ch.CancelResources(r.Context(), domain.ID(r.PathValue("node_id")), id)
		if err != nil {
			resourceError(w, err)
			return
		}
		httpx.JSON(w, 200, v)
	})))
}
