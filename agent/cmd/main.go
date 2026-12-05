package main

import (
	"context"
	"io"
	"os"

	"github.com/nicccce/meshstrata/agent/internal/agent"
	"github.com/nicccce/meshstrata/internal/command"
	"github.com/nicccce/meshstrata/internal/config"
)

func main() {
	app := command.Component[config.Agent]{
		Name: "agent",
		Load: config.LoadAgent,
		Run:  agent.Run,
		ResultActions: map[string]func(context.Context, config.Agent, io.Reader) (any, error){
			"setup":            agent.Setup,
			"sample-resources": agent.SampleResources,
		},
		Actions: map[string]func(context.Context, config.Agent, io.Reader) error{
			"enroll":           agent.Enroll,
			"prepare-runtime":  agent.PrepareRuntime,
			"import-materials": agent.ImportMaterials,
			"stop-runtime":     agent.StopRuntime,
		},
		Healthcheck: func(ctx context.Context, cfg config.Agent) (any, error) {
			return agent.CheckHealth(ctx, cfg)
		},
	}
	os.Exit(command.Execute(app, os.Args[1:], os.Stdout, os.Stderr))
}
