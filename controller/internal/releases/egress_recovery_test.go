package releases

import (
	"strings"
	"testing"
	"time"

	"github.com/nicccce/meshstrata/controller/internal/storage/dbgen"
	"github.com/nicccce/meshstrata/internal/control"
	"github.com/nicccce/meshstrata/internal/domain"
)

// The Agent boundary supplies a failed apply followed by its authenticated local
// restriction receipt and Hello. The services, SQLite, task history and original
// B08 intent stay alive throughout; no replacement DELETE or process reopen.
func TestI03AppliedCleanupFailureRecoversFromRestriction(t *testing.T) {
	for _, tc := range []struct {
		name       string
		applied    bool
		rollback   string
		staleProof bool
		allowed    bool
	}{
		{"confirmed-recovery", true, "failed", false, true},
		{"unapplied-failure-stays-fenced", false, "failed", false, false},
		{"pending-rollback-stays-fenced", true, "pending", false, false},
		{"old-proof-replay-stays-fenced", true, "failed", true, false},
	} {
		t.Run(tc.name, func(t *testing.T) {
			checkAppliedCleanupRecovery(t, tc.applied, tc.rollback, tc.staleProof, tc.allowed)
		})
	}
}

func checkAppliedCleanupRecovery(t *testing.T, applied bool, rollback string, staleProof, allowed bool) {
	j := jointFor(t, 1)
	var node domain.ID
	for id := range j.reports {
		node = id
	}
	route := j.publish(j.draft("recovery", []domain.ID{node}))
	one := j.subscription("removed", route)
	survivor := j.subscription("retained", route)
	var base dbgen.B04NodeState
	var grant dbgen.B04Grant
	must(t, j.store.Read(j.ctx, func(q *dbgen.Queries) error {
		var err error
		base, err = q.B04GetState(j.ctx, string(node))
		if err != nil {
			return err
		}
		grant, err = q.B04GetGrant(j.ctx, string(one.Entries[0].IdentityID))
		return err
	}))
	_, err := j.subs.Delete(j.ctx, domain.Mutation{ExpectedRevision: one.Entity.Revision, IdempotencyKey: "original-delete"}, one.Entity.ID)
	must(t, err)
	var intent dbgen.B08Intent
	readIntent := func() {
		t.Helper()
		must(t, j.store.Read(j.ctx, func(q *dbgen.Queries) error {
			rows, e := q.B08RevisionEntries(j.ctx, dbgen.B08RevisionEntriesParams{SubscriptionID: string(one.Entity.ID), Revision: 1})
			if e == nil {
				intent = rows[0]
			}
			return e
		}))
	}
	readIntent()
	original := intent
	must(t, j.subs.Reconcile(j.ctx, domain.ID(intent.ID)))
	sent := j.dispatch()
	if len(sent) != 1 {
		t.Fatal("missing original cleanup")
	}
	c := sent[0]
	key, err := j.s.Resolve(j.ctx, node, c.TaskID)
	must(t, err)
	reader, err := j.s.Open(j.ctx, node, key)
	must(t, err)
	reader.Close()
	failed := j.result(c, 1, false)
	failed.Applied, failed.Verification = applied, domain.Failed
	failed.Rollback, failed.Cleanup = rollback, "pending"
	failed.Issue = &domain.Problem{Code: "AGENT_APPLY_FAILED"}
	_, err = j.s.RecordResult(j.ctx, node, failed)
	must(t, err)
	must(t, j.subs.Reconcile(j.ctx, domain.ID(intent.ID)))
	readIntent()
	if intent.CleanupGeneration != 1 || intent.CleanupTaskID.Valid {
		t.Fatal("recovery must preserve intent and advance once")
	}
	blocked := func(label string) {
		t.Helper()
		if _, e := j.s.NodeSnapshot(j.ctx, node); e == nil {
			t.Fatal(label + " admitted uncertain baseline")
		}
	}
	blocked("failed apply")
	var origin dbgen.TaskNode
	must(t, j.store.Read(j.ctx, func(q *dbgen.Queries) error {
		var e error
		origin, e = q.GetTaskNode(j.ctx, dbgen.GetTaskNodeParams{TaskID: grant.OriginTaskID.String, NodeID: string(node)})
		return e
	}))
	j.now = j.now.Add(time.Second)
	r := j.result(control.Command{TaskID: domain.ID(grant.OriginTaskID.String), NodeID: node, TargetRevision: domain.Revision(origin.TargetRevision), TargetDigest: origin.TargetDigest}, 2, false)
	r.Applied, r.Cleanup = false, "pending"
	r.Restrictions = []control.Restriction{{IdentityID: domain.ID(grant.IdentityID), ListenerID: domain.ID(grant.ListenerID), Generation: domain.Revision(grant.Generation), Reason: "revoked", Epoch: 1, ObservedAt: j.now, EffectiveDigest: strings.Repeat("c", 64)}}
	// A result for another origin is never accepted as evidence for this grant.
	wrong := r
	wrong.TaskID, wrong.TargetRevision, wrong.TargetDigest = c.TaskID, c.TargetRevision, c.TargetDigest
	if _, e := j.s.RecordResult(j.ctx, node, wrong); e == nil {
		t.Fatal("wrong grant Origin accepted")
	}
	_, err = j.s.RecordResult(j.ctx, node, r)
	must(t, err)
	blocked("pending restriction")
	confirmedAt := j.now
	r.Sequence, r.Cleanup, r.ConfirmedAt = 3, "confirmed", &confirmedAt
	_, err = j.s.RecordResult(j.ctx, node, r)
	must(t, err)
	blocked("receipt without matched Hello")
	if staleProof {
		// A later failed result must invalidate an earlier proof. Replaying the
		// exact durable proof must not refresh its original receive timestamp.
		j.now = j.now.Add(time.Second)
		failed.Sequence = 2
		_, err = j.s.RecordResult(j.ctx, node, failed)
		must(t, err)
		fresh, e := j.s.RecordResult(j.ctx, node, r)
		must(t, e)
		if fresh {
			t.Fatal("proof replay refreshed evidence")
		}
	}
	hello := control.Hello{Runtime: true, NodeID: node, AppliedRevision: domain.Revision(base.AppliedRevision), AppliedDigest: base.ArtifactDigest, RevocationEpoch: 1, PendingResults: []control.Result{}}
	wrongHello := hello
	wrongHello.AppliedDigest = strings.Repeat("d", 64)
	if e := j.s.Hello(j.ctx, node, wrongHello); e == nil {
		t.Fatal("wrong artifact Hello accepted")
	}
	blocked("unmatched Hello")
	must(t, j.s.Hello(j.ctx, node, hello))
	j.refresh()
	if !allowed {
		blocked("unsupported failure or stale evidence")
		return
	}
	_, err = j.s.NodeSnapshot(j.ctx, node)
	must(t, err)
	must(t, j.subs.Reconcile(j.ctx, domain.ID(intent.ID)))
	readIntent()
	if !intent.CleanupTaskID.Valid || intent.CleanupTaskID.String == string(c.TaskID) {
		t.Fatal("no new attempt within original operation")
	}
	blocked("queued successor")
	j.finish(domain.ID(intent.CleanupTaskID.String), true)
	must(t, j.subs.Reconcile(j.ctx, domain.ID(intent.ID)))
	readIntent()
	if intent.CleanupState != "confirmed" || intent.CleanupID != original.CleanupID || intent.IdentityKey != original.IdentityKey || intent.EntryKey != original.EntryKey || intent.Generation != original.Generation {
		t.Fatal("original intent did not settle intact")
	}
	old := j.row(c.TaskID)
	if old.State != "failed" {
		t.Fatal("failed history rewritten")
	}
	fresh, err := j.s.RecordResult(j.ctx, node, failed)
	must(t, err)
	if fresh {
		t.Fatal("late duplicate accepted twice")
	}
	retained, err := j.subs.Get(j.ctx, survivor.Entity.ID)
	must(t, err)
	if retained.Entries[0].IdentityID != survivor.Entries[0].IdentityID {
		t.Fatal("survivor replaced")
	}
	_, err = j.subs.Delete(j.ctx, domain.Mutation{ExpectedRevision: retained.Entity.Revision, IdempotencyKey: "separate-survivor-cleanup"}, retained.Entity.ID)
	must(t, err)
	j.cleanup(retained.Entity.ID)
}
