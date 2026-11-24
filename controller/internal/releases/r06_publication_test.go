package releases

import (
	"sync/atomic"
	"testing"
	"time"

	"github.com/nicccce/meshstrata/controller/internal/storage/dbgen"
	"github.com/nicccce/meshstrata/internal/domain"
)

func TestR06PublicationHTTPWorkerOverlap(t *testing.T) {
	j := jointFor(t, 1)
	var node domain.ID
	for id := range j.reports {
		node = id
	}
	d := j.draft("concurrent", []domain.ID{node})
	p, e := j.routes.SaveDraft(j.ctx, domain.Mutation{IdempotencyKey: "save"}, d)
	must(t, e)
	review, e := j.routes.ValidateDraft(j.ctx, p)
	must(t, e)
	if len(review.Blocking) != 0 {
		t.Fatal(review)
	}
	paused, resume := make(chan struct{}), make(chan struct{})
	var calls atomic.Int32
	j.s.options.V2Session = func(node domain.ID) V2Session {
		if calls.Add(1) == 1 {
			close(paused)
			select {
			case <-resume:
			case <-j.ctx.Done():
			}
		}
		return V2Session{SessionID: "authenticated-test-session", RecoveryFormat: 2}
	}
	service := j.routes
	type result struct {
		task domain.TaskAccepted
		err  error
	}
	first, second := make(chan result, 1), make(chan result, 1)
	m := domain.Mutation{ExpectedRevision: 1, IdempotencyKey: "publish"}
	deadline := j.now.Add(time.Minute)
	go func() { task, e := service.PublishDraft(j.ctx, m, p, deadline); first <- result{task, e} }()
	<-paused
	var pub string
	must(t, j.raw().QueryRow("SELECT id FROM b06_publications WHERE route_id=?", p.ID).Scan(&pub))
	go func() { task, e := service.ResumePublication(j.ctx, domain.ID(pub)); second <- result{task, e} }()
	// The old implementation lets the worker accept while the HTTP compiler
	// has passed its initial task lookup. The coordinator makes the worker wait instead.
	var b result
	gotSecond := false
	select {
	case b = <-second:
		gotSecond = true
		must(t, b.err)
		j.finish(b.task.TaskID, false)
	case <-time.After(time.Second):
	}
	close(resume)
	a := <-first
	if !gotSecond {
		b = <-second
	}
	must(t, a.err)
	must(t, b.err)
	if a.task.TaskID == "" || a.task != b.task {
		t.Fatal("concurrent callers lost the exact accepted task")
	}
	j.finish(a.task.TaskID, false)
	_, e = service.ReconcilePublication(j.ctx, a.task.TaskID)
	must(t, e)
	// Simulate losing both responses; exact replay uses the durable task.
	replay, e := service.PublishDraft(j.ctx, m, p, deadline)
	must(t, e)
	if replay != a.task {
		t.Fatal("response loss changed task")
	}
	var count int
	must(t, j.raw().QueryRow("SELECT count(*) FROM tasks WHERE subject_id=?", p.ID).Scan(&count))
	if count != 1 {
		t.Fatal("duplicate task", count)
	}
	var row dbgen.B06Publication
	must(t, j.store.Read(j.ctx, func(q *dbgen.Queries) error { var e error; row, e = q.B06Publication(j.ctx, pub); return e }))
	if row.State != "published" {
		t.Fatal("false failure overwrote accepted publication", row.State)
	}
}

func TestR06PublicationReviewRefreshAndUserEdit(t *testing.T) {
	j := jointFor(t, 1)
	var node domain.ID
	for id := range j.reports {
		node = id
	}
	d := j.draft("edit", []domain.ID{node})
	p, e := j.routes.SaveDraft(j.ctx, domain.Mutation{IdempotencyKey: "save-edit"}, d)
	must(t, e)
	v, e := j.routes.ValidateDraft(j.ctx, p)
	must(t, e)
	if len(v.Blocking) != 0 {
		t.Fatal(v)
	}
	j.refresh() // A new inventory receipt for unchanged prepared Pins.
	d.ID = p.ID
	d.Name = "real user edit"
	edited, e := j.routes.SaveDraft(j.ctx, domain.Mutation{ExpectedRevision: p.Revision, IdempotencyKey: "edit"}, d)
	must(t, e)
	_, e = j.routes.PublishDraft(j.ctx, domain.Mutation{ExpectedRevision: p.Revision, IdempotencyKey: "old-pin"}, p, j.now.Add(time.Minute))
	code(t, e, domain.RevisionConflict)
	task, e := j.routes.PublishDraft(j.ctx, domain.Mutation{ExpectedRevision: edited.Revision, IdempotencyKey: "edited-pin"}, edited, j.now.Add(time.Minute))
	must(t, e)
	j.finish(task.TaskID, false)
	var count int
	must(t, j.raw().QueryRow("SELECT count(*) FROM tasks WHERE subject_id=?", p.ID).Scan(&count))
	if count != 1 {
		t.Fatal("old Pin was published")
	}
}
