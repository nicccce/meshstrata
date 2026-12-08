package logpolicy

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	channel "github.com/nicccce/meshstrata/controller/internal/control"
	protocol "github.com/nicccce/meshstrata/internal/control"
	"github.com/nicccce/meshstrata/internal/domain"
	"github.com/nicccce/meshstrata/internal/httpx"
	"io"
	"net/http"
)

func decode(w http.ResponseWriter, r *http.Request, out any, limit int64) error {
	raw, e := io.ReadAll(http.MaxBytesReader(w, r.Body, limit))
	if e != nil || r.Header.Get("Content-Type") != "application/json" || r.URL.RawQuery != "" || r.URL.ForceQuery || !protocol.UniqueJSON(raw) {
		return problem("INVALID_ARGUMENT")
	}
	dec := json.NewDecoder(bytes.NewReader(raw))
	dec.DisallowUnknownFields()
	if dec.Decode(out) != nil || dec.Decode(new(any)) != io.EOF {
		return problem("INVALID_ARGUMENT")
	}
	return nil
}
func failure(w http.ResponseWriter, err error) {
	code, status := "LOG_POLICY_UNAVAILABLE", 503
	var p *domain.Problem
	if errors.As(err, &p) {
		code = string(p.Code)
		status = 409
		switch p.Code {
		case domain.InvalidArgument:
			status = 400
		case domain.NotFound:
			status = 404
		case domain.Forbidden:
			status = 403
		}
		httpx.JSON(w, status, domain.ErrorResponse{Error: *p})
		return
	}
	switch {
	case errors.Is(err, channel.ErrLogPolicyUnsupported):
		code, status = "LOG_POLICY_UNSUPPORTED", 501
	case errors.Is(err, channel.ErrLogPolicyBusy):
		code, status = "LOG_POLICY_BUSY", 409
	case errors.Is(err, context.DeadlineExceeded):
		code, status = "LOG_POLICY_TIMEOUT", 504
	case errors.Is(err, context.Canceled):
		code, status = "CANCELLED", 409
	}
	httpx.Error(w, status, code)
}
func (s *Service) Handler() http.Handler {
	mux := http.NewServeMux()
	add := func(pattern string, write bool, fn func(http.ResponseWriter, *http.Request) (any, error)) {
		h := http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
			w.Header().Set("Cache-Control", "no-store")
			w.Header().Set("Referrer-Policy", "no-referrer")
			if r.URL.RawQuery != "" || r.URL.ForceQuery {
				failure(w, problem("INVALID_ARGUMENT"))
				return
			}
			v, e := fn(w, r)
			if e != nil {
				failure(w, e)
				return
			}
			httpx.JSON(w, 200, v)
		})
		var guarded http.Handler = s.Guard.Read(h)
		if write {
			guarded = s.Guard.Write(h)
		}
		mux.Handle(pattern, guarded)
	}
	add("GET /api/v1/settings/logs", false, func(_ http.ResponseWriter, r *http.Request) (any, error) { return s.Get(r.Context()) })
	add("PUT /api/v1/settings/logs", true, func(w http.ResponseWriter, r *http.Request) (any, error) {
		var in SaveInput
		if e := decode(w, r, &in, 2048); e != nil {
			return nil, e
		}
		return s.Save(r.Context(), in)
	})
	add("POST /api/v1/settings/logs/debug", true, func(w http.ResponseWriter, r *http.Request) (any, error) {
		var in DebugInput
		if e := decode(w, r, &in, 2048); e != nil {
			return nil, e
		}
		return s.StartDebug(r.Context(), in)
	})
	add("DELETE /api/v1/settings/logs/debug", true, func(w http.ResponseWriter, r *http.Request) (any, error) {
		var in Mutation
		if e := decode(w, r, &in, 2048); e != nil {
			return nil, e
		}
		return s.StopDebug(r.Context(), in)
	})
	add("GET /api/v1/nodes/{node_id}/logs/policy", false, func(_ http.ResponseWriter, r *http.Request) (any, error) {
		return s.Node(r.Context(), domain.ID(r.PathValue("node_id")))
	})
	add("POST /api/v1/nodes/{node_id}/logs/policy/refresh", true, func(w http.ResponseWriter, r *http.Request) (any, error) {
		var in struct {
			RequestID domain.ID `json:"request_id"`
		}
		if e := decode(w, r, &in, 512); e != nil {
			return nil, e
		}
		if !in.RequestID.Valid() {
			return nil, problem("INVALID_ARGUMENT")
		}
		return s.Refresh(r.Context(), domain.ID(r.PathValue("node_id")))
	})
	return mux
}
