package subscriptions

import (
	"testing"

	"github.com/nicccce/meshstrata/controller/internal/stage3"
	"github.com/nicccce/meshstrata/internal/control"
	"github.com/nicccce/meshstrata/internal/domain"
)

func TestUDPRequiresTUNAndAnEnabledRoute(t *testing.T) {
	r := newRig(t)
	d := r.draft()
	d.Preferences.BusinessUDP = true
	for _, mode := range []string{"system_proxy", "tun"} {
		d.Preferences.Mode = mode
		if _, err := r.s.Create(r.ctx, mutation(0, mode), d); err == nil {
			t.Fatal("allowed UDP without a compatible route", mode)
		}
	}
}

func TestUDPEntryCannotConfirmFromPublicationAlone(t *testing.T) {
	r := newRig(t)
	r.route.Tail.BusinessUDP = true
	var err error
	r.route.Pin.Digest, err = stage3.RouteDigest(r.route)
	if err != nil {
		t.Fatal(err)
	}
	_, op, token := r.create("missing-proof")
	r.run(op)
	r.publish(op, false)
	r.run(op)
	r.deny(token)
	if r.intent(op).State != "failed" {
		t.Fatal("entry with no node evidence was confirmed")
	}
}

func TestUDPRequiresCompletePathEvidence(t *testing.T) {
	r := newRig(t)
	a, b := testID("node", 1), testID("node", 2)
	tail := control.RouteTail{Hops: []control.HopSpec{{NodeID: a}, {NodeID: b}}}
	one := domain.NodeResult{NodeID: a, Applied: true, Verification: domain.Verified, Rollback: "none", ConfirmedAt: &r.now}
	two := one
	two.NodeID = b
	if !verifiedPath(tail, []domain.NodeResult{two, one}) {
		t.Fatal("valid reverse-order results rejected")
	}
	for _, bad := range []domain.NodeResult{one, {NodeID: b}, {NodeID: b, Applied: true, Verification: domain.NotChecked, Rollback: "none", ConfirmedAt: &r.now}} {
		if verifiedPath(tail, []domain.NodeResult{one, bad}) {
			t.Fatal("unverified or duplicate hop accepted")
		}
	}
}
