package agent

import (
	"context"
	"io"

	"github.com/nicccce/meshstrata/agent/internal/resources"
	"github.com/nicccce/meshstrata/internal/config"
)

// SampleResources is a local one-shot ResultAction. It neither opens the running
// Agent's state nor creates missing state, and never reads its stdin argument.
func SampleResources(ctx context.Context, cfg config.Agent, _ io.Reader) (any, error) {
	return resources.Sample(ctx, resources.Request{DiskPath: cfg.StateDir})
}
