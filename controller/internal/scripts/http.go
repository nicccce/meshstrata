package scripts

import (
	"bytes"
	"database/sql"
	"encoding/json"
	"errors"
	"io"
	"mime"
	"net/http"
	"strings"
	"unicode/utf8"

	"github.com/nicccce/meshstrata/internal/control"
	"github.com/nicccce/meshstrata/internal/domain"
	"github.com/nicccce/meshstrata/internal/httpx"
)

type Guard interface {
	Read(http.Handler) http.Handler
	Write(http.Handler) http.Handler
}

func (s *Service) Register(mux *http.ServeMux, g Guard) {
	const base = "/api/v1/scripts"
	mux.Handle("GET "+base, g.Read(http.HandlerFunc(s.serve)))
	mux.Handle("GET "+base+"/{id}", g.Read(http.HandlerFunc(s.serve)))
	for _, op := range []string{"PUT " + base + "/{id}", "DELETE " + base + "/{id}", "POST " + base + "/{id}/run", "POST " + base + "/{id}/cancel"} {
		mux.Handle(op, g.Write(http.HandlerFunc(s.serve)))
	}
}

func decode(w http.ResponseWriter, r *http.Request, dst any) bool {
	typ, _, e := mime.ParseMediaType(r.Header.Get("Content-Type"))
	if e != nil || typ != "application/json" {
		return false
	}
	raw, e := io.ReadAll(http.MaxBytesReader(w, r.Body, 256<<10))
	if e != nil || !utf8.Valid(raw) || !control.UniqueJSON(raw) {
		return false
	}
	dec := json.NewDecoder(bytes.NewReader(raw))
	dec.DisallowUnknownFields()
	return dec.Decode(dst) == nil && dec.Decode(new(any)) == io.EOF
}

func (s *Service) serve(w http.ResponseWriter, r *http.Request) {
	ctx, id := r.Context(), r.PathValue("id")
	if r.URL.RawQuery != "" || r.URL.ForceQuery || id != "" && (!domain.ID(id).Valid() || !strings.HasPrefix(id, "script_") || len(id) != 39) {
		httpx.Error(w, 400, "INVALID_ARGUMENT")
		return
	}
	var err error
	switch r.Method {
	case "GET", "HEAD":
		if id == "" {
			items, e := s.list(ctx)
			if e != nil {
				replyError(w, e)
				return
			}
			httpx.JSON(w, 200, map[string]any{"items": items, "runtime": s.runtime, "network_allowed": s.network})
			return
		}
	case "PUT":
		var in input
		if !decode(w, r, &in) {
			httpx.Error(w, 400, "INVALID_ARGUMENT")
			return
		}
		err = s.save(ctx, id, in)
	case "POST", "DELETE":
		var c command
		if !decode(w, r, &c) {
			httpx.Error(w, 400, "INVALID_ARGUMENT")
			return
		}
		op := "delete"
		if r.Method == "POST" {
			op = "run"
			if strings.HasSuffix(r.URL.Path, "/cancel") {
				op = "cancel"
			}
		}
		err = s.action(ctx, id, op, c)
		if err == nil && op == "delete" {
			w.Header().Set("Cache-Control", "no-store")
			w.WriteHeader(204)
			return
		}
	}
	if err != nil {
		replyError(w, err)
		return
	}
	d, err := s.get(ctx, id)
	if err != nil {
		replyError(w, err)
		return
	}
	httpx.JSON(w, 200, d)
}

func replyError(w http.ResponseWriter, err error) {
	var p *domain.Problem
	if errors.Is(err, sql.ErrNoRows) {
		httpx.Error(w, 404, "NOT_FOUND")
		return
	}
	if errors.As(err, &p) {
		status := 409
		switch p.Code {
		case domain.InvalidArgument:
			status = 400
		case domain.NotFound:
			status = 404
		case "SCRIPT_DISABLED", "SCRIPT_NETWORK_DISABLED":
			status = 403
		}
		httpx.JSON(w, status, domain.ErrorResponse{Error: *p})
		return
	}
	httpx.Error(w, 503, "SCRIPT_UNAVAILABLE")
}
