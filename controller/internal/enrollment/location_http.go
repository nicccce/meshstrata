package enrollment

import (
	"github.com/nicccce/meshstrata/internal/domain"
	"net/http"
)

func (s *Service) locationRoutes(mux *http.ServeMux) {
	mux.Handle("GET /api/v1/settings/location", s.guard.Read(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		v, e := s.LocationSettings(r.Context())
		if e != nil {
			failure(w, e)
			return
		}
		respond(w, 200, v)
	})))
	mux.Handle("PUT /api/v1/settings/location", s.guard.Write(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		var in LocationSettingsInput
		if !body(w, r, &in) {
			return
		}
		v, e := s.SaveLocationSettings(r.Context(), in)
		if e != nil {
			failure(w, e)
			return
		}
		respond(w, 200, v)
	})))
	mux.Handle("GET /api/v1/nodes/{node_id}/location", s.guard.Read(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		v, e := s.Location(r.Context(), domain.ID(r.PathValue("node_id")))
		if e != nil {
			failure(w, e)
			return
		}
		respond(w, 200, v)
	})))
	mux.Handle("POST /api/v1/nodes/{node_id}/location", s.guard.Write(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		var in LocationRequest
		if !body(w, r, &in) {
			return
		}
		v, e := s.RequestLocation(r.Context(), domain.ID(r.PathValue("node_id")), in)
		if e != nil {
			failure(w, e)
			return
		}
		respond(w, 202, v)
	})))
	// Bounded batch of explicitly selected nodes, with per-node CAS and outcomes.
	mux.Handle("POST /api/v1/nodes/location-batch", s.guard.Write(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		var in struct {
			Nodes []struct {
				NodeID domain.ID `json:"node_id"`
				LocationRequest
			} `json:"nodes"`
		}
		if !body(w, r, &in) {
			return
		}
		if len(in.Nodes) == 0 || len(in.Nodes) > 50 {
			failure(w, problem(domain.InvalidArgument))
			return
		}
		out := []any{}
		for _, n := range in.Nodes {
			v, e := s.RequestLocation(r.Context(), n.NodeID, n.LocationRequest)
			if e != nil {
				p := domain.Problem{Code: "INTERNAL_ERROR"}
				if known, ok := e.(*domain.Problem); ok {
					p = *known
				}
				out = append(out, map[string]any{"node_id": n.NodeID, "error": p})
				continue
			}
			out = append(out, map[string]any{"node_id": n.NodeID, "location": v})
		}
		respond(w, 202, map[string]any{"items": out})
	})))
}
