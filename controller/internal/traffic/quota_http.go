package traffic

import (
	"bytes"
	"context"
	"crypto/sha256"
	"database/sql"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"mime"
	"net/http"
	"net/url"
	"strconv"
	"strings"
	"time"

	"github.com/nicccce/meshstrata/controller/internal/storage/dbgen"
	"github.com/nicccce/meshstrata/internal/control"
	"github.com/nicccce/meshstrata/internal/domain"
	"github.com/nicccce/meshstrata/internal/httpx"
)

type quotaInput struct {
	domain.Mutation
	Disable      bool         `json:"disable,omitempty"`
	Policy       *quotaPolicy `json:"policy,omitempty"`
	SetUsedBytes *string      `json:"set_used_bytes,omitempty"`
}

func validNodeID(id string) bool {
	return len(id) == len("node_")+32 && strings.HasPrefix(id, "node_") && domain.ID(id).Valid()
}

func parseBytes(raw string) (int64, bool) {
	n, err := strconv.ParseInt(raw, 10, 64)
	return n, err == nil && n >= 0 && strconv.FormatInt(n, 10) == raw
}

func (in quotaInput) config(id string, now time.Time) (dbgen.NodeTrafficQuota, bool) {
	m := dbgen.NodeTrafficQuota{NodeID: id, Revision: int64(in.ExpectedRevision) + 1, Direction: "both", ResetDay: 1, WarnPercent: 80}
	if !in.ExpectedRevision.Valid() || in.ExpectedRevision >= domain.MaxRevision || len(in.IdempotencyKey) == 0 || len(in.IdempotencyKey) > 128 || strings.ContainsFunc(in.IdempotencyKey, func(c rune) bool { return c < 33 || c > 126 }) {
		return m, false
	}
	p := in.Policy
	if in.Disable {
		return m, p == nil && in.SetUsedBytes == nil
	}
	if p == nil || !control.TrafficInterfaceName(p.Interface) || p.Direction != "rx" && p.Direction != "tx" && p.Direction != "both" ||
		p.WarnPercent < 1 || p.WarnPercent > 99 || p.ResetDay < 1 || p.ResetDay > 31 ||
		p.UTCOffset == nil || *p.UTCOffset < -12 || *p.UTCOffset > 14 {
		return m, false
	}
	limit, ok := parseBytes(p.LimitBytes)
	if !ok || limit == 0 {
		return m, false
	}
	m.InterfaceName, m.Direction, m.LimitBytes = p.Interface, p.Direction, limit
	m.WarnPercent, m.ResetDay, m.UtcOffset = p.WarnPercent, p.ResetDay, *p.UTCOffset
	if in.SetUsedBytes != nil {
		m.BaselineSlot = control.TrafficSlot(now)
		m.BaselineBytes, ok = parseBytes(*in.SetUsedBytes)
	}
	return m, ok
}

func (s *Service) updateQuota(ctx context.Context, id string, in quotaInput, now time.Time) (quotaView, error) {
	var result quotaView
	next, valid := in.config(id, now)
	if !valid {
		return result, &domain.Problem{Code: domain.InvalidArgument}
	}
	raw, err := json.Marshal(in)
	if err != nil {
		return result, err
	}
	digest := fmt.Sprintf("%x", sha256.Sum256(raw))
	scope := "traffic-quota:" + id
	err = s.db.Write(ctx, func(q *dbgen.Queries) error {
		current, err := quotaConfig(ctx, q, id)
		if err != nil {
			return err
		}
		prior, err := q.B02GetMutation(ctx, dbgen.B02GetMutationParams{Scope: scope, IdempotencyKey: in.IdempotencyKey})
		switch {
		case err == nil:
			if prior.RequestDigest != digest {
				return &domain.Problem{Code: domain.IdempotencyConflict}
			}
			// Replay returns today's view without moving a saved baseline.
			next = current
		case errors.Is(err, sql.ErrNoRows):
			rev := domain.Revision(current.Revision)
			if rev != in.ExpectedRevision {
				return &domain.Problem{Code: domain.RevisionConflict, CurrentRevision: &rev}
			}
			if in.SetUsedBytes == nil && current.InterfaceName == next.InterfaceName && current.Direction == next.Direction &&
				current.ResetDay == next.ResetDay && current.UtcOffset == next.UtcOffset {
				next.BaselineSlot, next.BaselineBytes = current.BaselineSlot, current.BaselineBytes
			}
			if err = q.SaveTrafficQuota(ctx, dbgen.SaveTrafficQuotaParams(next)); err != nil {
				return err
			}
			if err = q.B02InsertMutation(ctx, dbgen.B02InsertMutationParams{Scope: scope, IdempotencyKey: in.IdempotencyKey, RequestDigest: digest, NodeID: id, Revision: next.Revision}); err != nil {
				return err
			}
		default:
			return err
		}
		result, err = readQuota(ctx, q, next, now, true)
		return err
	})
	return result, err
}

func quotaReply(w http.ResponseWriter, value any, err error) {
	if err == nil {
		httpx.JSON(w, 200, value)
		return
	}
	var p *domain.Problem
	if errors.As(err, &p) {
		status := http.StatusConflict
		switch p.Code {
		case domain.InvalidArgument:
			status = http.StatusBadRequest
		case domain.NotFound:
			status = http.StatusNotFound
		}
		httpx.JSON(w, status, domain.ErrorResponse{Error: *p})
		return
	}
	httpx.Error(w, http.StatusServiceUnavailable, "USAGE_UNAVAILABLE")
}

func (s *Service) PutQuota(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("node_id")
	typ, _, err := mime.ParseMediaType(r.Header.Get("Content-Type"))
	if err != nil || typ != "application/json" || !validNodeID(id) || r.URL.RawQuery != "" || r.URL.ForceQuery {
		httpx.Error(w, 400, "INVALID_ARGUMENT")
		return
	}
	raw, err := io.ReadAll(http.MaxBytesReader(w, r.Body, 4096))
	var in quotaInput
	dec := json.NewDecoder(bytes.NewReader(raw))
	dec.DisallowUnknownFields()
	if err != nil || !control.UniqueJSON(raw) || dec.Decode(&in) != nil || dec.Decode(new(any)) != io.EOF {
		httpx.Error(w, 400, "INVALID_ARGUMENT")
		return
	}
	result, err := s.updateQuota(r.Context(), id, in, time.Now().UTC())
	quotaReply(w, result, err)
}

// Quotas reads one node or a visible page in a single snapshot. Interface
// suggestions are only needed when editing an individual node.
func (s *Service) Quotas(w http.ResponseWriter, r *http.Request) {
	values, err := url.ParseQuery(r.URL.RawQuery)
	ids := values["node_id"]
	if err != nil || len(values) != 1 || len(ids) == 0 || len(ids) > 25 {
		httpx.Error(w, 400, "INVALID_ARGUMENT")
		return
	}
	seen := map[string]bool{}
	for _, id := range ids {
		if !validNodeID(id) || seen[id] {
			httpx.Error(w, 400, "INVALID_ARGUMENT")
			return
		}
		seen[id] = true
	}
	now := time.Now().UTC()
	out := make([]quotaView, 0, len(ids))
	err = s.db.Read(r.Context(), func(q *dbgen.Queries) error {
		for _, id := range ids {
			m, e := quotaConfig(r.Context(), q, id)
			if e != nil {
				return e
			}
			v, e := readQuota(r.Context(), q, m, now, len(ids) == 1)
			if e != nil {
				return e
			}
			out = append(out, v)
		}
		return nil
	})
	quotaReply(w, map[string]any{"items": out}, err)
}
