package agent

import (
	"context"
	"errors"
	"testing"

	"github.com/nicccce/meshstrata/internal/config"
)

type resourceInputMustNotBeRead struct{}

func (resourceInputMustNotBeRead) Read([]byte) (int, error) { panic("resource action read stdin") }

func TestResourceActionUsesCancellationWithoutStateOrInput(t *testing.T) {
	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	cfg := config.Agent{Common: config.Common{StateDir: t.TempDir() + "/never-created"}}
	if _, err := SampleResources(ctx, cfg, resourceInputMustNotBeRead{}); !errors.Is(err, context.Canceled) {
		t.Fatal(err)
	}
}
