package controller

import (
	"net/http"

	"github.com/nicccce/meshstrata/internal/httpx"
)

// FrontendCapabilities describes installed API composition, never host verification
// or end-to-end journey acceptance. Keep absent journeys unavailable until wired.
type FrontendCapabilities struct {
	Contract   string           `json:"contract"`
	InstanceID string           `json:"instance_id"`
	API        FrontendAPIs     `json:"api"`
	Journeys   FrontendJourneys `json:"journeys"`
}
type FrontendAPIs struct {
	Auth          bool `json:"auth"`
	Nodes         bool `json:"nodes"`
	Tasks         bool `json:"tasks"`
	Preparation   bool `json:"preparation"`
	Routes        bool `json:"routes"`
	Catalog       bool `json:"catalog"`
	Egress        bool `json:"egress"`
	Subscriptions bool `json:"subscriptions"`
}
type FrontendJourneys struct {
	NodeSetup     string `json:"node_setup"`
	DualReality   string `json:"dual_reality"`
	CleanupStatus string `json:"cleanup_status"`
	BoundedLogs   string `json:"bounded_logs"`
}

func capabilitiesHandler(instance string, v2 bool) http.Handler {
	projection := FrontendCapabilities{
		Contract: "meshstrata.frontend.v1", InstanceID: instance,
		API:      FrontendAPIs{Auth: true, Nodes: true, Tasks: true, Preparation: v2, Routes: v2, Catalog: v2, Egress: v2, Subscriptions: v2},
		Journeys: FrontendJourneys{NodeSetup: "unavailable", DualReality: "unavailable", CleanupStatus: "unavailable", BoundedLogs: "unavailable"},
	}
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		httpx.JSON(w, http.StatusOK, projection)
	})
}
