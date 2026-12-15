package control

import (
	"bytes"
	"encoding/json"
	"io"
	"net/http"

	protocol "github.com/nicccce/meshstrata/internal/control"
)

func (s *Server) recordTraffic(w http.ResponseWriter, r *http.Request) {
	id, _, err := s.authenticate(r)
	if err != nil {
		reply(w, http.StatusUnauthorized, "UNAUTHENTICATED")
		return
	}
	if r.URL.EscapedPath() != protocol.TrafficHistoryPath || r.URL.RawQuery != "" || r.URL.ForceQuery ||
		r.Header.Get("Content-Type") != "application/json" {
		reply(w, http.StatusBadRequest, "INVALID_ARGUMENT")
		return
	}
	raw, err := io.ReadAll(http.MaxBytesReader(w, r.Body, protocol.TrafficReportBytes))
	if err != nil || !protocol.UniqueJSON(raw) {
		reply(w, http.StatusBadRequest, "INVALID_ARGUMENT")
		return
	}
	var report protocol.TrafficReport
	decoder := json.NewDecoder(bytes.NewReader(raw))
	decoder.DisallowUnknownFields()
	current := protocol.TrafficSlot(s.o.Now())
	if decoder.Decode(&report) != nil || decoder.Decode(new(any)) != io.EOF || !report.Valid() ||
		report.Slot < current-2 || report.Slot > current+1 {
		reply(w, http.StatusBadRequest, "INVALID_ARGUMENT")
		return
	}
	if err := s.o.RecordTraffic(r.Context(), id, report); err != nil {
		reply(w, http.StatusServiceUnavailable, "USAGE_UNAVAILABLE")
		return
	}
	w.Header().Set("Cache-Control", "no-store")
	w.WriteHeader(http.StatusNoContent)
}
