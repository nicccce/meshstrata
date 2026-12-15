package subscriptions

import (
	"bytes"
	"context"
	"testing"
	"time"

	"github.com/nicccce/meshstrata/controller/internal/stage3"
	"github.com/nicccce/meshstrata/internal/control"
	"github.com/nicccce/meshstrata/internal/domain"
)

func publishReplacementFixture(t *testing.T, r *rig) control.Pin {
	t.Helper()
	r.otherRoute = r.route
	r.otherRoute.Name = "New route"
	digest, err := stage3.RouteDigest(r.otherRoute)
	if err != nil {
		t.Fatal(err)
	}
	r.otherRoute.Pin = control.Pin{ID: r.route.Pin.ID, Revision: 2, Digest: digest}
	r.exec(`INSERT INTO b06_route_versions(route_id,revision,name,draft_digest,egress_id,egress_revision,egress_digest,node_default,business_udp) VALUES (?,2,'new',?,?,1,?,1,0)`, r.route.Pin.ID, digest, r.route.Tail.Egress.ID, r.route.Tail.Egress.Digest)
	r.exec(`INSERT INTO b06_publications(id,route_id,revision,idem_key,deadline,state) VALUES ('pub_route_two',?,2,'pub-two',?,'published')`, r.route.Pin.ID, stamp(r.now.Add(time.Hour)))
	r.exec(`INSERT INTO b06_published_versions(route_id,revision,publication_id,route_digest,confirmed) VALUES (?,2,'pub_route_two',?,1)`, r.route.Pin.ID, digest)
	r.exec(`INSERT INTO b06_route_heads(route_id,revision) VALUES (?,2)`, r.route.Pin.ID)
	return r.otherRoute.Pin
}

func TestRouteAdoptionKeepsConfirmedDownloadUntilSwitch(t *testing.T) {
	r := newRig(t)
	v, old, token := r.create("create")
	r.run(old)
	r.publish(old, false)
	r.run(old)
	before, err := r.s.DownloadFull(r.ctx, token)
	if err != nil {
		t.Fatal(err)
	}
	before = bytes.Clone(before)
	pin := publishReplacementFixture(t, r)
	result, err := r.s.AdoptRoute(r.ctx, mutation(1, "adopt"), v.Entity.ID, pin)
	if err != nil {
		t.Fatal(err)
	}
	if result.RouteAdoption == nil || result.RouteAdoption.State != "pending" || result.SnapshotRevision != 1 || result.Entries[0].Route.Pin != r.route.Pin {
		t.Fatal("confirmed snapshot not visible during adoption")
	}
	if replay, err := r.s.AdoptRoute(r.ctx, mutation(1, "adopt"), v.Entity.ID, pin); err != nil || replay.Entity.Revision != result.Entity.Revision {
		t.Fatal("adoption replay failed", err)
	}
	if got, err := r.s.DownloadFull(r.ctx, token); err != nil || !bytes.Equal(got, before) {
		t.Fatal("old download changed while pending", err)
	}
	if _, err := r.s.Renew(r.ctx, mutation(2, "pending-renew"), v.Entity.ID, r.now.Add(2*time.Hour)); err == nil {
		t.Fatal("pending adoption allowed concurrent edit")
	}
	candidate := domain.ID("")
	for _, op := range mustPending(t, r) {
		if op != old {
			candidate = op
		}
	}
	if candidate == "" {
		t.Fatal("missing candidate")
	}
	if r.intent(candidate).EntryKey == r.intent(old).EntryKey {
		t.Fatal("physical entry was reused")
	}
	r.run(candidate)
	if got, err := r.s.DownloadFull(r.ctx, token); err != nil || !bytes.Equal(got, before) {
		t.Fatal("old download changed before confirmation", err)
	}
	// Complete the cutover during generation from the old snapshot. The
	// same URL should return the newly authorized bytes, never the stale ones.
	r.onBuild = func() {
		r.onBuild = nil
		r.publish(candidate, false)
		r.run(candidate)
	}
	if got, err := r.s.DownloadFull(r.ctx, token); err != nil || bytes.Equal(got, before) {
		t.Fatal("download did not retry across cutover", err)
	}
	view, err := r.s.Get(r.ctx, v.Entity.ID)
	if err != nil {
		t.Fatal(err)
	}
	if view.RouteAdoption == nil || view.RouteAdoption.State != "confirmed" || view.Entries[0].Route.Pin != pin {
		t.Fatal("candidate not selected")
	}
	if got, err := r.s.DownloadFull(r.ctx, token); err != nil || bytes.Equal(got, before) {
		t.Fatal("old URL did not return candidate", err)
	}
}

func TestRouteAdoptionFailurePreservesConfirmedSnapshot(t *testing.T) {
	r := newRig(t)
	v, old, token := r.create("create")
	r.run(old)
	r.publish(old, false)
	r.run(old)
	before, err := r.s.DownloadFull(r.ctx, token)
	if err != nil {
		t.Fatal(err)
	}
	before = bytes.Clone(before)
	pin := publishReplacementFixture(t, r)
	if _, err := r.s.AdoptRoute(r.ctx, mutation(1, "adopt"), v.Entity.ID, pin); err != nil {
		t.Fatal(err)
	}
	var candidate domain.ID
	for _, op := range mustPending(t, r) {
		if op != old {
			candidate = op
		}
	}
	r.run(candidate)
	task := r.tasks[candidate]
	result := r.results[task]
	result.State = "failed"
	r.results[task] = result
	r.run(candidate)
	view, err := r.s.Get(r.ctx, v.Entity.ID)
	if err != nil || view.RouteAdoption == nil || view.RouteAdoption.State != "failed" || view.Entries[0].Route.Pin != r.route.Pin {
		t.Fatal("failure did not restore old snapshot", err)
	}
	if got, err := r.s.DownloadFull(r.ctx, token); err != nil || !bytes.Equal(got, before) {
		t.Fatal("old download unavailable after failure", err)
	}
	if _, err := r.s.Renew(r.ctx, mutation(2, "after-failure"), v.Entity.ID, r.now.Add(2*time.Hour)); err != nil {
		t.Fatal("failure blocked later edit", err)
	}
}

type rejectingPublish struct {
	stage3.EntryRoutes
	clock func() time.Time
}

func (r rejectingPublish) ApplyEntry(_ context.Context, change stage3.EntryChange) (domain.TaskAccepted, error) {
	if !change.Entry.Deadline.After(r.clock()) {
		return domain.TaskAccepted{}, problem(domain.TaskExpired)
	}
	return domain.TaskAccepted{}, problem(domain.RevisionConflict)
}

func TestRouteAdoptionExpiresWhenNoTaskWasAccepted(t *testing.T) {
	r := newRig(t)
	v, old, token := r.create("create")
	r.run(old)
	r.publish(old, false)
	r.run(old)
	before, err := r.s.DownloadFull(r.ctx, token)
	if err != nil {
		t.Fatal(err)
	}
	pin := publishReplacementFixture(t, r)
	if _, err := r.s.AdoptRoute(r.ctx, mutation(1, "adopt"), v.Entity.ID, pin); err != nil {
		t.Fatal(err)
	}
	ids := mustPending(t, r)
	if len(ids) != 1 || ids[0] == old {
		t.Fatalf("expected exactly one candidate, got %v", ids)
	}
	candidate := ids[0]
	r.s.o.Routes = rejectingPublish{EntryRoutes: r, clock: func() time.Time { return r.now }}
	if err := r.s.Reconcile(r.ctx, candidate); err == nil {
		t.Fatal("dispatch did not surface the temporary conflict")
	}
	if intent := r.intent(candidate); intent.State != "dispatching" || intent.TaskID.Valid {
		t.Fatal("candidate did not reach dispatch without a task")
	}
	r.now = r.now.Add(releaseWindow + time.Second)
	if err := r.s.Reconcile(r.ctx, candidate); err != nil {
		t.Fatal(err)
	}
	view, err := r.s.Get(r.ctx, v.Entity.ID)
	if err != nil || view.RouteAdoption == nil || view.RouteAdoption.State != "failed" || view.DesiredRevision != 1 {
		t.Fatal("candidate expiry did not restore the old snapshot", err)
	}
	if got, err := r.s.DownloadFull(r.ctx, token); err != nil || !bytes.Equal(got, before) {
		t.Fatal("candidate expiry affected the original URL", err)
	}
}

func mustPending(t *testing.T, r *rig) []domain.ID {
	t.Helper()
	ids, err := r.s.PendingIntents(r.ctx, "", 128)
	if err != nil {
		t.Fatal(err)
	}
	return ids
}
