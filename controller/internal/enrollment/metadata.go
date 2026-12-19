package enrollment

import (
	"context"
	"database/sql"
	"errors"
	"strings"
	"time"
	"unicode"
	"unicode/utf8"

	"github.com/nicccce/meshstrata/controller/internal/storage/dbgen"
	"github.com/nicccce/meshstrata/internal/domain"
)

// This revision belongs only to display metadata. NodeRevision is informational;
// editing location/tags never advances runtime CAS, revocation or enrollment.
type NodeMetadata struct {
	NodeID         domain.ID       `json:"node_id"`
	Revision       domain.Revision `json:"revision"`
	NodeRevision   domain.Revision `json:"node_revision"`
	Country        string          `json:"country"`
	City           string          `json:"city"`
	ManualLocation bool            `json:"manual_location"`
	Regulation     string          `json:"regulation"`
	Tags           []string        `json:"tags"`
	UpdatedAt      string          `json:"updated_at"`
}
type MetadataInput struct {
	domain.Mutation
	Name       *string  `json:"name,omitempty"`
	Country    string   `json:"country"`
	City       string   `json:"city"`
	Regulation string   `json:"regulation"`
	Tags       []string `json:"tags"`
}

func metadataText(value string, limit int) bool {
	if !utf8.ValidString(value) || utf8.RuneCountInString(value) > limit {
		return false
	}
	for _, c := range value {
		if unicode.IsControl(c) {
			return false
		}
	}
	return true
}
func metadataSnapshot(ctx context.Context, q *dbgen.Queries, id domain.ID, now time.Time) (NodeMetadata, error) {
	n, e := q.GetNode(ctx, string(id))
	if e != nil {
		return NodeMetadata{}, missing(e)
	}
	if n.RemovedAt.Valid {
		return NodeMetadata{}, problem(domain.NotFound)
	}
	out := NodeMetadata{NodeID: id, Revision: 1, NodeRevision: domain.Revision(n.Revision), Country: n.Country.String, City: n.City.String, ManualLocation: n.ManualLocation != 0, Regulation: "unknown", Tags: []string{}, UpdatedAt: n.UpdatedAt}
	m, e := q.B13GetMetadata(ctx, string(id))
	if e != nil && !errors.Is(e, sql.ErrNoRows) {
		return out, e
	}
	if e == nil {
		out.Revision = domain.Revision(m.Revision)
		out.Regulation = m.Regulation
		out.UpdatedAt = m.UpdatedAt
	}
	tags, e := q.B13Tags(ctx, string(id))
	if e != nil {
		return out, e
	}
	if tags != nil {
		out.Tags = tags
	}
	if !out.ManualLocation {
		loc, err := q.B13Location(ctx, string(id))
		if err != nil && !errors.Is(err, sql.ErrNoRows) {
			return out, err
		}
		if err == nil {
			ip, _ := locationIP(n)
			expiry, _ := time.Parse(time.RFC3339Nano, loc.ExpiresAt)
			if loc.Ip != ip || loc.State != "located" || !now.Before(expiry) {
				out.Country = ""
				out.City = ""
			}
		}
	}
	return out, nil
}
func (s *Service) Metadata(ctx context.Context, id domain.ID) (NodeMetadata, error) {
	var out NodeMetadata
	if !id.Valid() {
		return out, problem(domain.InvalidArgument)
	}
	e := s.repo.db.Read(ctx, func(q *dbgen.Queries) error {
		var e error
		out, e = metadataSnapshot(ctx, q, id, s.options.Now())
		return e
	})
	return out, e
}
func (s *Service) RenameDisplay(ctx context.Context, id domain.ID, m domain.Mutation, name string) (NodeMetadata, error) {
	var out NodeMetadata
	name = strings.TrimSpace(name)
	if !id.Valid() || !m.ExpectedRevision.Valid() || !validKey(m.IdempotencyKey) || !validName(name) {
		return out, problem(domain.InvalidArgument)
	}
	hash := requestHash(struct {
		domain.Mutation
		Name string `json:"name"`
	}{Mutation: m, Name: name})
	scope := "metadata:" + string(id)
	now := stamp(s.options.Now())
	e := s.repo.db.Write(ctx, func(q *dbgen.Queries) error {
		current, e := metadataSnapshot(ctx, q, id, s.options.Now())
		if e != nil {
			return e
		}
		old, e := q.B02GetMutation(ctx, dbgen.B02GetMutationParams{Scope: scope, IdempotencyKey: m.IdempotencyKey})
		if e == nil {
			if old.RequestDigest != hash {
				return problem(domain.IdempotencyConflict)
			}
			out = current
			return nil
		}
		if !errors.Is(e, sql.ErrNoRows) {
			return e
		}
		if current.Revision != m.ExpectedRevision {
			return conflict(int64(current.Revision))
		}
		if e = q.B13InitMetadata(ctx, dbgen.B13InitMetadataParams{NodeID: string(id), UpdatedAt: now}); e != nil {
			return e
		}
		changed, e := q.B13UpdateMetadata(ctx, dbgen.B13UpdateMetadataParams{NodeID: string(id), Revision: int64(m.ExpectedRevision), Regulation: current.Regulation, UpdatedAt: now})
		if e != nil {
			return e
		}
		if changed != 1 {
			return conflict(int64(current.Revision))
		}
		changed, e = q.B13SetNodeName(ctx, dbgen.B13SetNodeNameParams{Name: name, UpdatedAt: now, ID: string(id)})
		if e != nil {
			return e
		}
		if changed != 1 {
			return problem(domain.NotFound)
		}
		if e = q.B02InsertMutation(ctx, dbgen.B02InsertMutationParams{Scope: scope, IdempotencyKey: m.IdempotencyKey, RequestDigest: hash, NodeID: string(id), Revision: int64(m.ExpectedRevision) + 1}); e != nil {
			return e
		}
		out, e = metadataSnapshot(ctx, q, id, s.options.Now())
		return e
	})
	return out, e
}
func (s *Service) UpdateMetadata(ctx context.Context, id domain.ID, in MetadataInput) (NodeMetadata, error) {
	var out NodeMetadata
	in.Country = strings.TrimSpace(in.Country)
	in.City = strings.TrimSpace(in.City)
	if in.Name != nil {
		trimmed := strings.TrimSpace(*in.Name)
		if !validName(trimmed) {
			return out, problem(domain.InvalidArgument)
		}
		in.Name = &trimmed
	}
	if !id.Valid() || !in.ExpectedRevision.Valid() || !validKey(in.IdempotencyKey) || !metadataText(in.Country, 80) || !metadataText(in.City, 80) || in.Tags == nil || len(in.Tags) > 16 {
		return out, problem(domain.InvalidArgument)
	}
	if in.Regulation != "unknown" && in.Regulation != "strong_regulation" && in.Regulation != "weak_regulation" {
		return out, problem(domain.InvalidArgument)
	}
	seen := map[string]bool{}
	for i, tag := range in.Tags {
		tag = strings.TrimSpace(tag)
		if tag == "" || !metadataText(tag, 32) || seen[tag] {
			return out, problem(domain.InvalidArgument)
		}
		seen[tag] = true
		in.Tags[i] = tag
	}
	hash := requestHash(in)
	scope := "metadata:" + string(id)
	now := stamp(s.options.Now())
	e := s.repo.db.Write(ctx, func(q *dbgen.Queries) error {
		current, e := metadataSnapshot(ctx, q, id, s.options.Now())
		if e != nil {
			return e
		}
		old, e := q.B02GetMutation(ctx, dbgen.B02GetMutationParams{Scope: scope, IdempotencyKey: in.IdempotencyKey})
		if e == nil {
			if old.RequestDigest != hash {
				return problem(domain.IdempotencyConflict)
			}
			out = current
			return nil
		}
		if !errors.Is(e, sql.ErrNoRows) {
			return e
		}
		if current.Revision != in.ExpectedRevision {
			return conflict(int64(current.Revision))
		}
		if e = q.B13InitMetadata(ctx, dbgen.B13InitMetadataParams{NodeID: string(id), UpdatedAt: now}); e != nil {
			return e
		}
		changed, e := q.B13UpdateMetadata(ctx, dbgen.B13UpdateMetadataParams{NodeID: string(id), Revision: int64(in.ExpectedRevision), Regulation: in.Regulation, UpdatedAt: now})
		if e != nil {
			return e
		}
		if changed != 1 {
			return conflict(int64(current.Revision))
		}
		changed, e = q.B13SetManualLocation(ctx, dbgen.B13SetManualLocationParams{ID: string(id), Country: sql.NullString{String: in.Country, Valid: in.Country != ""}, City: sql.NullString{String: in.City, Valid: in.City != ""}})
		if e != nil {
			return e
		}
		if changed != 1 {
			return problem(domain.NotFound)
		}
		if in.Name != nil {
			changed, e = q.B13SetNodeName(ctx, dbgen.B13SetNodeNameParams{Name: *in.Name, UpdatedAt: now, ID: string(id)})
			if e != nil {
				return e
			}
			if changed != 1 {
				return problem(domain.NotFound)
			}
		}
		if e = q.B13ClearTags(ctx, string(id)); e != nil {
			return e
		}
		for i, tag := range in.Tags {
			if e = q.B13InsertTag(ctx, dbgen.B13InsertTagParams{NodeID: string(id), Position: int64(i), Tag: tag}); e != nil {
				return e
			}
		}
		if e = q.B02InsertMutation(ctx, dbgen.B02InsertMutationParams{Scope: scope, IdempotencyKey: in.IdempotencyKey, RequestDigest: hash, NodeID: string(id), Revision: int64(in.ExpectedRevision) + 1}); e != nil {
			return e
		}
		out, e = metadataSnapshot(ctx, q, id, s.options.Now())
		return e
	})
	return out, e
}
