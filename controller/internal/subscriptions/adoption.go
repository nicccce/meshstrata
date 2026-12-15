package subscriptions

import (
	"context"
	"database/sql"
	"errors"
	"time"

	"github.com/nicccce/meshstrata/controller/internal/stage3"
	"github.com/nicccce/meshstrata/controller/internal/storage/dbgen"
	"github.com/nicccce/meshstrata/internal/control"
	"github.com/nicccce/meshstrata/internal/domain"
	"github.com/nicccce/meshstrata/internal/secretstore"
)

func noPendingAdoption(ctx context.Context, q *dbgen.Queries, id string) error {
	_, err := q.B08PendingRouteAdoption(ctx, id)
	if errors.Is(err, sql.ErrNoRows) {
		return nil
	}
	if err != nil {
		return err
	}
	return problem(domain.RevisionConflict)
}

func publishedHeadMatches(ctx context.Context, q *dbgen.Queries, pin control.Pin) error {
	rev, err := q.B06RouteHead(ctx, string(pin.ID))
	if err != nil {
		return err
	}
	if rev != int64(pin.Revision) {
		return problem(domain.RevisionConflict)
	}
	row, err := q.B06PublishedVersion(ctx, dbgen.B06PublishedVersionParams{RouteID: string(pin.ID), Revision: rev})
	if err != nil {
		return err
	}
	if row.RouteDigest != pin.Digest {
		return problem(domain.RevisionConflict)
	}
	return stage3.RequireActive(ctx, q, "route", pin.ID)
}

// AdoptRoute stages a replacement identity while the confirmed snapshot remains live.
func (s *Service) AdoptRoute(ctx context.Context, m domain.Mutation, id domain.ID, pin control.Pin) (stage3.SubscriptionView, error) {
	var empty stage3.SubscriptionView
	if err := checkMutation(m, false); err != nil {
		return empty, err
	}
	if !id.Valid() || !pin.Valid() {
		return empty, invalid("/route")
	}
	req, err := makeRequest("adopt_route", m, struct {
		ID    domain.ID
		Route control.Pin
	}{id, pin})
	if err != nil {
		return empty, invalid("")
	}
	if out, ok, err := s.replay(ctx, req); ok || err != nil {
		return out, err
	}
	if err := s.tick(ctx); err != nil {
		return empty, localError(ctx, err)
	}
	var old editing
	var now time.Time
	var previous dbgen.B08Intent
	err = s.o.DB.Read(ctx, func(q *dbgen.Queries) error {
		var e error
		now, e = dbNow(ctx, q)
		if e != nil {
			return e
		}
		old, e = getEditing(ctx, q, id, m)
		if e != nil {
			return e
		}
		if !eligible(old.sub, now) || !old.head.ConfirmedRevision.Valid || old.head.ConfirmedRevision.Int64 != old.head.DesiredRevision {
			return problem(domain.RevisionConflict)
		}
		if e = publishedHeadMatches(ctx, q, pin); e != nil {
			return e
		}
		for _, item := range old.selected {
			if item.RouteID == string(pin.ID) {
				previous = item
			}
		}
		if previous.ID == "" || previous.State != "confirmed" || previous.RevokedAt.Valid || previous.RouteRevision >= int64(pin.Revision) {
			return problem(domain.RevisionConflict)
		}
		valid, e := currentIdentity(ctx, q, previous)
		if e != nil {
			return e
		}
		if !valid {
			return problem(domain.RevisionConflict)
		}
		return nil
	})
	if err != nil {
		if out, ok, replayErr := s.replay(ctx, req); ok || replayErr != nil {
			return out, replayErr
		}
		return empty, localError(ctx, err)
	}
	d, err := clone(old.draft)
	if err != nil {
		return empty, localError(ctx, err)
	}
	for index := range d.Routes {
		if d.Routes[index].ID == pin.ID {
			d.Routes[index] = pin
		}
	}
	plan, err := s.prepareConfig(ctx, d, int64(m.ExpectedRevision)+1, old, false, pin.ID, now)
	if err != nil {
		return empty, localError(ctx, err)
	}
	return s.mutate(ctx, req, func(q *dbgen.Queries, now time.Time) (stage3.SubscriptionView, error) {
		row, e := q.B08Subscription(ctx, string(id))
		if e != nil {
			return empty, e
		}
		if e = requireCAS(row, m); e != nil {
			return empty, e
		}
		if !eligible(row, now) {
			return empty, problem(domain.TaskExpired)
		}
		if e = noPendingAdoption(ctx, q, string(id)); e != nil {
			return empty, e
		}
		head, e := q.B08Head(ctx, string(id))
		if e != nil {
			return empty, e
		}
		if !head.ConfirmedRevision.Valid || head.DesiredRevision != old.head.DesiredRevision || head.ConfirmedRevision.Int64 != old.head.DesiredRevision {
			return empty, problem(domain.RevisionConflict)
		}
		if e = publishedHeadMatches(ctx, q, pin); e != nil {
			return empty, e
		}
		current, e := q.B08Intent(ctx, previous.ID)
		if e != nil {
			return empty, e
		}
		valid, e := currentIdentity(ctx, q, current)
		if e != nil {
			return empty, e
		}
		if !valid || current.State != "confirmed" || current.RevokedAt.Valid {
			return empty, problem(domain.RevisionConflict)
		}
		at := stamp(now)
		if e = affected(q.B08ChangeConfig(ctx, dbgen.B08ChangeConfigParams{ID: row.ID, Expected: row.Revision, Name: d.Name,
			ProfileID: string(d.Profile.ID), ProfileRevision: int64(d.Profile.Revision), ExpiresAt: stamp(d.ExpiresAt),
			AllRoutesGroup: flag(plan.prefs.AllRoutesGroup), GroupByExit: flag(plan.prefs.GroupByExit), ClientMode: plan.prefs.Mode, UpdatedAt: at})); e != nil {
			return empty, e
		}
		if e = q.B08InsertRevision(ctx, plan.rev); e != nil {
			return empty, e
		}
		var candidate string
		for position, item := range plan.entries {
			if item.fresh != nil {
				if item.snapshot.Route.Pin.ID != pin.ID || item.fresh.Deadline <= at {
					return empty, problem(domain.RevisionConflict)
				}
				if e = q.B01InsertCredential(ctx, dbgen.B01InsertCredentialParams{ID: item.fresh.CredentialRef, Purpose: string(secretstore.ProxyEntry), KeyID: item.sealed.KeyID, Ciphertext: item.sealed.Ciphertext, CreatedAt: at}); e != nil {
					return empty, e
				}
				if e = q.B08InsertIntent(ctx, *item.fresh); e != nil {
					return empty, e
				}
				candidate = item.intent
			} else {
				intent, e := q.B08Intent(ctx, item.intent)
				if e != nil {
					return empty, e
				}
				if intent.State != "confirmed" || intent.RevokedAt.Valid || intent.ExpiresAt <= at {
					return empty, problem(domain.RevisionConflict)
				}
			}
			if e = q.B08InsertRevisionEntry(ctx, dbgen.B08InsertRevisionEntryParams{SubscriptionID: row.ID, Revision: plan.rev.Revision, Position: int64(position), RouteID: string(item.snapshot.Route.Pin.ID), IntentID: item.intent}); e != nil {
				return empty, e
			}
		}
		if candidate == "" {
			return empty, problem(domain.RevisionConflict)
		}
		if e = affected(q.B08AdvanceDesired(ctx, dbgen.B08AdvanceDesiredParams{Next: plan.rev.Revision, SubscriptionID: row.ID, Expected: head.DesiredRevision})); e != nil {
			return empty, e
		}
		if e = q.B08InsertRouteAdoption(ctx, dbgen.B08InsertRouteAdoptionParams{SubscriptionID: row.ID, Revision: plan.rev.Revision, FromRevision: head.DesiredRevision, OldIntentID: previous.ID, NewIntentID: candidate}); e != nil {
			return empty, e
		}
		return getView(ctx, q, row.ID, now)
	})
}
