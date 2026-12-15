package business

import (
	"context"
	"crypto/sha256"
	"database/sql"
	"encoding/hex"
	"encoding/json"
	"errors"
	"net/http"
	"sync"
	"time"

	channel "github.com/nicccce/meshstrata/controller/internal/control"
	"github.com/nicccce/meshstrata/controller/internal/stage3"
	"github.com/nicccce/meshstrata/controller/internal/storage/dbgen"
	"github.com/nicccce/meshstrata/controller/internal/subscriptions"
	protocol "github.com/nicccce/meshstrata/internal/control"
	"github.com/nicccce/meshstrata/internal/domain"
	"github.com/nicccce/meshstrata/internal/httpx"
)

type usageSource interface {
	ReadUsage(context.Context, domain.ID, []protocol.UsageIdentity) (protocol.UsageSnapshot, error)
}
type UsageCounts struct {
	Connections *string `json:"active_connections"`
	Uploaded    *string `json:"active_uploaded_bytes"`
	Downloaded  *string `json:"active_downloaded_bytes"`
	Total       *string `json:"active_total_bytes"`
}

func usageCounts(v *protocol.UsageStats) UsageCounts {
	if v == nil {
		return UsageCounts{}
	}
	return UsageCounts{&v.Connections, &v.Uploaded, &v.Downloaded, &v.Total}
}

type UsageRow struct {
	NodeID domain.ID `json:"node_id"`
	protocol.UsageIdentity
	Route            protocol.Pin `json:"route"`
	State            string       `json:"state"`
	Reason           string       `json:"reason,omitempty"`
	SampleStartedAt  *time.Time   `json:"sample_started_at"`
	SampleFinishedAt *time.Time   `json:"sample_finished_at"`
	UsageCounts
}
type UsageHistory struct {
	Uploaded    *string `json:"uploaded_bytes"`
	Downloaded  *string `json:"downloaded_bytes"`
	Connections *string `json:"connections_established"`
}
type UsageView struct {
	Contract             string          `json:"contract"`
	RequestID            domain.ID       `json:"request_id"`
	SubscriptionID       domain.ID       `json:"subscription_id"`
	SubscriptionRevision domain.Revision `json:"subscription_revision"`
	DesiredRevision      domain.Revision `json:"desired_revision"`
	Semantics            string          `json:"semantics"`
	State                string          `json:"state"`
	Coverage             string          `json:"coverage"`
	StartedAt            time.Time       `json:"started_at"`
	FinishedAt           time.Time       `json:"finished_at"`
	Entries              []UsageRow      `json:"entries"`
	Totals               *UsageCounts    `json:"totals"`
	History              UsageHistory    `json:"history"`
	HistoryReason        string          `json:"history_reason"`
}
type usageCache struct {
	sub     domain.ID
	scope   string
	started time.Time
	pending bool
	view    *UsageView
}
type usageScopeEntry struct {
	Active        bool
	Node          domain.ID
	ID            protocol.UsageIdentity
	Route         protocol.Pin
	ExpiresAt     time.Time
	RevokedAt     *time.Time
	Sync, Cleanup string
}
type usageScope struct {
	ID                domain.ID
	Revision, Desired domain.Revision
	ExpiresAt         time.Time
	RevokedAt         *time.Time
	Active            bool
	Entries           []usageScopeEntry
}

func (s *Service) usageScope(ctx context.Context, id domain.ID) (usageScope, error) {
	var out usageScope
	err := s.DB.Read(ctx, func(q *dbgen.Queries) error {
		row, err := q.B08Subscription(ctx, string(id))
		if err != nil {
			return err
		}
		head, err := q.B08Head(ctx, string(id))
		if err != nil {
			return err
		}
		expiry, err := time.Parse(time.RFC3339Nano, row.ExpiresAt)
		if err != nil {
			return err
		}
		out = usageScope{ID: id, Revision: domain.Revision(row.Revision), Desired: domain.Revision(head.DesiredRevision), ExpiresAt: expiry, Entries: []usageScopeEntry{}}
		if row.RevokedAt.Valid {
			at, e := time.Parse(time.RFC3339Nano, row.RevokedAt.String)
			if e != nil {
				return e
			}
			out.RevokedAt = &at
		}
		now := time.Now().UTC()
		out.Active = out.RevokedAt == nil && now.Before(expiry)
		viewRevision, err := subscriptions.ViewRevision(ctx, q, head)
		if err != nil {
			return err
		}
		entries, err := q.B08RevisionEntries(ctx, dbgen.B08RevisionEntriesParams{SubscriptionID: string(id), Revision: viewRevision})
		if err != nil {
			return err
		}
		if len(entries) > protocol.UsageMaxEntries {
			return problem("USAGE_CAPACITY")
		}
		for _, i := range entries {
			var route stage3.PublishedRoute
			if json.Unmarshal([]byte(i.RouteJson), &route) != nil || len(route.Tail.Hops) == 0 {
				return problem("USAGE_QUERY_STALE")
			}
			pin := protocol.Pin{ID: domain.ID(i.RouteID), Revision: domain.Revision(i.RouteRevision), Digest: i.RouteDigest}
			digest, e := stage3.RouteDigest(route)
			if e != nil || pin != route.Pin || digest != pin.Digest {
				return problem("USAGE_QUERY_STALE")
			}
			exp, e := time.Parse(time.RFC3339Nano, i.ExpiresAt)
			if e != nil {
				return e
			}
			var revoked *time.Time
			if i.RevokedAt.Valid {
				at, e := time.Parse(time.RFC3339Nano, i.RevokedAt.String)
				if e != nil {
					return e
				}
				revoked = &at
			}
			out.Entries = append(out.Entries, usageScopeEntry{Active: revoked == nil && now.Before(exp), Node: route.Tail.Hops[0].NodeID, ID: protocol.UsageIdentity{EntryID: domain.ID(i.EntryKey), IdentityID: domain.ID(i.IdentityKey), Generation: domain.Revision(i.Generation)}, Route: pin, ExpiresAt: exp, RevokedAt: revoked, Sync: i.State, Cleanup: i.CleanupState})
		}
		return nil
	})
	if errors.Is(err, sql.ErrNoRows) {
		err = problem(domain.NotFound)
	}
	return out, err
}

func (v usageScope) fingerprint() string {
	raw, _ := json.Marshal(v)
	h := sha256.Sum256(raw)
	return hex.EncodeToString(h[:])
}
func usageReason(err error) string {
	switch {
	case errors.Is(err, channel.ErrUsageOffline):
		return "offline"
	case errors.Is(err, channel.ErrUsageUnsupported):
		return "unsupported"
	case errors.Is(err, channel.ErrUsageBusy):
		return "busy"
	case errors.Is(err, channel.ErrUsageCapacity):
		return "capacity"
	case errors.Is(err, context.DeadlineExceeded):
		return "timed_out"
	default:
		return "runtime_unavailable"
	}
}
func (s *Service) queryUsage(w http.ResponseWriter, r *http.Request) {
	w.Header().Set("Cache-Control", "no-store")
	w.Header().Set("Referrer-Policy", "no-referrer")
	r.Body = http.MaxBytesReader(w, r.Body, 512)
	var in struct {
		RequestID domain.ID `json:"request_id"`
	}
	id := domain.ID(r.PathValue("id"))
	if !id.Valid() || decode(w, r, &in) != nil || !in.RequestID.Valid() {
		httpx.Error(w, 400, "INVALID_ARGUMENT")
		return
	}
	totalCtx, totalCancel := context.WithTimeout(r.Context(), 10*time.Second)
	defer totalCancel()
	scope, err := s.usageScope(totalCtx, id)
	if err != nil {
		usageHTTPError(w, err)
		return
	}
	pin := scope.fingerprint()
	now := time.Now().UTC()
	s.usageMu.Lock()
	if s.usageCache == nil {
		s.usageCache = map[domain.ID]*usageCache{}
	}
	active := 0
	for key, e := range s.usageCache {
		if !e.pending && now.Sub(e.started) > 10*time.Minute {
			delete(s.usageCache, key)
			continue
		}
		if e.pending {
			active++
		}
	}
	if old := s.usageCache[in.RequestID]; old != nil {
		copyOld := *old
		old = &copyOld
		s.usageMu.Unlock()
		if old.sub != id || old.scope != pin {
			httpx.Error(w, 409, "USAGE_QUERY_STALE")
		} else if old.pending {
			httpx.Error(w, 409, "USAGE_BUSY")
		} else if old.view == nil {
			httpx.Error(w, 409, "USAGE_QUERY_STALE")
		} else {
			httpx.JSON(w, 200, old.view)
		}
		return
	}
	for _, e := range s.usageCache {
		if e.sub == id {
			if e.pending {
				s.usageMu.Unlock()
				httpx.Error(w, 409, "USAGE_BUSY")
				return
			}
			if now.Sub(e.started) < 2*time.Second {
				s.usageMu.Unlock()
				w.Header().Set("Retry-After", "2")
				httpx.Error(w, 429, "USAGE_RATE_LIMIT")
				return
			}
		}
	}
	if active >= 8 || len(s.usageCache) >= 128 {
		s.usageMu.Unlock()
		httpx.Error(w, 503, "USAGE_CAPACITY")
		return
	}
	cache := &usageCache{sub: id, scope: pin, started: now, pending: true}
	s.usageCache[in.RequestID] = cache
	s.usageMu.Unlock()
	defer func() { s.usageMu.Lock(); cache.pending = false; s.usageMu.Unlock() }()
	collectCtx, cancel := context.WithTimeout(totalCtx, 8*time.Second)
	defer cancel()
	view := s.collectUsage(collectCtx, scope, in.RequestID, now)
	if r.Context().Err() != nil {
		httpx.Error(w, 409, "CANCELLED")
		return
	}
	latest, err := s.usageScope(totalCtx, id)
	if err != nil || latest.fingerprint() != pin {
		httpx.Error(w, 409, "USAGE_QUERY_STALE")
		return
	}
	view.FinishedAt = time.Now().UTC()
	s.usageMu.Lock()
	cache.view = &view
	cache.pending = false
	s.usageMu.Unlock()
	httpx.JSON(w, 200, view)
}
func usageHTTPError(w http.ResponseWriter, err error) {
	var p *domain.Problem
	if errors.As(err, &p) {
		switch p.Code {
		case "USAGE_CAPACITY":
			httpx.Error(w, 503, "USAGE_CAPACITY")
			return
		case "USAGE_QUERY_STALE":
			httpx.Error(w, 409, "USAGE_QUERY_STALE")
			return
		}
	}
	writeError(w, err)
}
func (s *Service) collectUsage(ctx context.Context, scope usageScope, id domain.ID, now time.Time) UsageView {
	v := UsageView{Contract: protocol.UsageContract, RequestID: id, SubscriptionID: scope.ID, SubscriptionRevision: scope.Revision, DesiredRevision: scope.Desired, Semantics: "active_connection_snapshot", State: "unavailable", Coverage: "none", StartedAt: now, Entries: make([]UsageRow, len(scope.Entries)), HistoryReason: "kernel_active_snapshot_only"}
	groups := map[domain.ID][]int{}
	for i, e := range scope.Entries {
		row := UsageRow{NodeID: e.Node, UsageIdentity: e.ID, Route: e.Route, State: "unavailable", Reason: "binding_unverified"}
		switch {
		case !scope.Active:
			row.Reason = "subscription_inactive"
		case e.RevokedAt != nil || !now.Before(e.ExpiresAt):
			row.Reason = "entry_inactive"
		case e.Sync != "confirmed" || !e.ID.Valid() || !e.Route.Valid() || !e.Node.Valid():
		default:
			groups[e.Node] = append(groups[e.Node], i)
		}
		v.Entries[i] = row
	}
	source, supported := s.Channel.(usageSource)
	type group struct {
		node    domain.ID
		indices []int
	}
	jobs := make(chan group, len(groups))
	for node, indices := range groups {
		jobs <- group{node, indices}
	}
	close(jobs)
	var wg sync.WaitGroup
	for worker := 0; worker < 4; worker++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			for job := range jobs {
				wanted := make([]protocol.UsageIdentity, len(job.indices))
				for i, index := range job.indices {
					wanted[i] = scope.Entries[index].ID
				}
				var snapshot protocol.UsageSnapshot
				var err error
				if !supported {
					err = channel.ErrUsageUnsupported
				} else if ctx.Err() != nil {
					err = ctx.Err()
				} else {
					snapshot, err = source.ReadUsage(ctx, job.node, wanted)
				}
				// The production channel validates exact cardinality, order and identities.
				// Validate again here so a future adapter cannot widen the public scope.
				if err == nil && !snapshot.Matches(protocol.UsageRequest{Entries: wanted}) {
					err = channel.ErrUsageUnavailable
				}
				for i, index := range job.indices {
					row := &v.Entries[index]
					if err != nil {
						row.Reason = usageReason(err)
						continue
					}
					got := snapshot.Entries[i]
					row.State, row.Reason = got.State, got.Reason
					row.SampleStartedAt = &snapshot.StartedAt
					row.SampleFinishedAt = &snapshot.FinishedAt
					row.UsageCounts = usageCounts(got.Stats)
				}
			}
		}()
	}
	wg.Wait()
	sum := protocol.UsageZero()
	good := 0
	for _, row := range v.Entries {
		if row.State != "available" {
			continue
		}
		good++
		n := protocol.UsageStats{Connections: *row.Connections, Uploaded: *row.Uploaded, Downloaded: *row.Downloaded, Total: *row.Total}
		next, ok := protocol.UsageSum(sum, n)
		if !ok {
			for i := range v.Entries {
				v.Entries[i].State = "unavailable"
				v.Entries[i].Reason = "counter_overflow"
				v.Entries[i].UsageCounts = UsageCounts{}
			}
			good = -1
			break
		}
		sum = next
	}
	if good > 0 {
		v.State = "partial"
		v.Coverage = "partial"
		if good == len(v.Entries) {
			v.State = "available"
			v.Coverage = "complete"
			c := usageCounts(&sum)
			v.Totals = &c
		}
	}
	return v
}
