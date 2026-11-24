package releases

import (
	"database/sql"
	"slices"
	"testing"

	"github.com/nicccce/meshstrata/controller/internal/routes"
	"github.com/nicccce/meshstrata/controller/internal/stage3"
	"github.com/nicccce/meshstrata/controller/internal/storage/dbgen"
	"github.com/nicccce/meshstrata/internal/control"
	"github.com/nicccce/meshstrata/internal/domain"
)

// Retire the same route heads/references as the ordinary archive transaction;
// only the authenticated Agent boundary is simulated by the joint fixture.
func (j *joint) archiveR06(rs ...stage3.PublishedRoute) {
	j.t.Helper()
	for _, r := range rs {
		must(j.t, j.store.Write(j.ctx, func(q *dbgen.Queries) error {
			if e := q.I03CDropRouteHead(j.ctx, string(r.Pin.ID)); e != nil {
				return e
			}
			refs, e := q.I03CRouteLinkReferences(j.ctx, string(r.Pin.ID))
			if e != nil {
				return e
			}
			for _, ref := range refs {
				if _, e = routes.RetireInternalReference(j.ctx, q, domain.ID(ref), j.now); e != nil {
					return e
				}
			}
			return nil
		}))
	}
}
func TestR06RetiringSiblings(t *testing.T) { retirementR06(t, false) }
func TestR06SenderOrder(t *testing.T)      { retirementR06(t, true) }
func retirementR06(t *testing.T, checkSender bool) {
	j := jointFor(t, 3)
	var nodes []domain.ID
	for id, r := range j.reports {
		nodes = append(nodes, id)
		r.Sockets[0].Spec.RequestedPort = 0
		r.Sockets[0].Pin = j.pin("socket", r.Sockets[0].Spec)
		j.reports[id] = r
	}
	slices.Sort(nodes)
	j.refresh()
	two := j.publish(j.draft("two", nodes[:2]))
	three := j.publish(j.draft("three", nodes))
	a := j.subscription("a", two, three)
	b := j.subscription("b", two)
	_, e := j.subs.Delete(j.ctx, domain.Mutation{ExpectedRevision: a.Entity.Revision, IdempotencyKey: "delete-a"}, a.Entity.ID)
	must(t, e)
	j.cleanup(a.Entity.ID)
	// The second identity still owns its exact suffix.
	var state string
	must(t, j.raw().QueryRow("SELECT l.state FROM b06_internal_links l WHERE l.node_id=? AND l.suffix_digest=?", nodes[1], func() string { tail := two.Tail; tail.Hops = tail.Hops[1:]; key, _ := tail.Key(); return key }()).Scan(&state))
	if state != "active" {
		t.Fatal("remaining identity lost link")
	}
	_, e = j.subs.Delete(j.ctx, domain.Mutation{ExpectedRevision: b.Entity.Revision, IdempotencyKey: "delete-b"}, b.Entity.ID)
	must(t, e)
	j.cleanup(b.Entity.ID)
	j.archiveR06(two, three)
	var links []dbgen.I03CRetiringLinksRow
	must(t, j.store.Read(j.ctx, func(q *dbgen.Queries) error {
		var e error
		links, e = q.I03CRetiringLinks(j.ctx, dbgen.I03CRetiringLinksParams{PageSize: 16})
		return e
	}))
	if len(links) != 3 {
		t.Fatalf("links: %d", len(links))
	}
	pin := func(l dbgen.I03CRetiringLinksRow) control.Pin {
		return control.Pin{ID: domain.ID(l.ID), Revision: domain.Revision(l.Revision), Digest: l.SuffixDigest}
	}
	var downstream dbgen.I03CRetiringLinksRow
	for _, l := range links {
		if domain.ID(l.NodeID) == nodes[2] {
			downstream = l
		}
	}
	// Its current parent can still send: no downstream cleanup task yet.
	if checkSender {
		_, err := j.s.RetireInternal(j.ctx, domain.Mutation{ExpectedRevision: 1, IdempotencyKey: "child-first"}, pin(downstream))
		code(t, err, domain.DependencyInUse)
	}
	for _, l := range links {
		if domain.ID(l.NodeID) != nodes[1] {
			continue
		}
		j.connections[nodes[1]] = false
		_, offline := j.s.RetireInternal(j.ctx, domain.Mutation{ExpectedRevision: 1, IdempotencyKey: "retire/" + l.ID}, pin(l))
		code(t, offline, domain.NotImplemented)
		j.connections[nodes[1]] = true
		task, e := j.s.RetireInternal(j.ctx, domain.Mutation{ExpectedRevision: 1, IdempotencyKey: "retire/" + l.ID}, pin(l))
		must(t, e)
		var pending int
		must(t, j.raw().QueryRow("SELECT count(*) FROM port_reservations p JOIN b06_internal_links l ON l.listener_id=p.listener_id WHERE l.id=? AND p.state='pending_cleanup'", l.ID).Scan(&pending))
		if pending != 1 {
			t.Fatal("port released before confirmation")
		}
		// Normal Controller reconstruction retains the accepted task and sealed artifact.
		j.reopen()
		j.compose()
		j.refresh()
		j.finish(task.TaskID, true)
		j.dispatch()
		replay, e := j.s.RetireInternal(j.ctx, domain.Mutation{ExpectedRevision: 1, IdempotencyKey: "retire/" + l.ID}, pin(l))
		must(t, e)
		if replay != task {
			t.Fatal("new task on replay")
		}
	}
	task, err := j.s.RetireInternal(j.ctx, domain.Mutation{ExpectedRevision: 1, IdempotencyKey: "child-first"}, pin(downstream))
	must(t, err)
	j.finish(task.TaskID, true)
	j.dispatch()
	var remaining int
	must(t, j.raw().QueryRow("SELECT count(*) FROM b06_internal_links WHERE state!='released'").Scan(&remaining))
	if remaining != 0 {
		t.Fatal("unreleased links", remaining)
	}
	for _, node := range nodes[1:] {
		snap, e := j.s.NodeSnapshot(j.ctx, node)
		must(t, e)
		if len(snap.Extended.Listeners) != 0 || len(snap.Extended.RetiredLinks) == 0 {
			t.Fatal("missing permanent retirement")
		}
	}
	// Historical publication facts remain intact.
	var confirmed sql.NullInt64
	must(t, j.raw().QueryRow("SELECT confirmed FROM b06_published_versions WHERE route_id=?", two.Pin.ID).Scan(&confirmed))
	if confirmed.Int64 != 1 {
		t.Fatal("history mutated")
	}
}
