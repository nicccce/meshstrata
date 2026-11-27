package runtime

import (
	"github.com/nicccce/meshstrata/internal/control"
	"github.com/nicccce/meshstrata/internal/domain"
	"testing"
	"time"
)

func TestSetupV2LocalPolicyCannotBeBypassedByLegacyArtifact(t *testing.T) {
	f := newFixture(t)
	v2Options(f)
	f.opts.PolicyV2 = func(control.BundleV2) error { return nil }
	r := launch(t, f.opts)
	b := bundle(1, 1, domain.Publish, listener(1, 18001, f.now.Add(time.Hour)))
	result := execute(t, r, f.command(b))
	if result.Applied || result.Issue == nil || result.Issue.Code != domain.Forbidden {
		t.Fatal("legacy artifact bypassed setup policy")
	}
	if len(f.state().Grants) != 0 {
		t.Fatal("rejected legacy artifact changed forwarding authorization")
	}
}
