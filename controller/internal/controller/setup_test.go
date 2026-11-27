package controller

import (
	"encoding/json"
	"net/http/httptest"
	"testing"
)

func TestSetupCapabilitiesExplicitVersionOnly(t *testing.T) {
	for _, v2 := range []bool{false, true} {
		for _, query := range []string{"", "?contract=meshstrata.frontend.v2", "?contract=meshstrata.frontend.v1", "?contract=meshstrata.frontend.v2&contract=meshstrata.frontend.v2", "?unknown=x"} {
			w := httptest.NewRecorder()
			capabilitiesHandler("instance", v2).ServeHTTP(w, httptest.NewRequest("GET", "/api/v1/capabilities"+query, nil))
			expected := 400
			if query == "" {
				expected = 200
			}
			if query == "?contract=meshstrata.frontend.v2" {
				expected = 501
				if v2 {
					expected = 200
				}
			}
			if w.Code != expected {
				t.Fatal(query, w.Code)
			}
			if w.Code == 200 {
				var p map[string]any
				json.Unmarshal(w.Body.Bytes(), &p)
				if p["journeys"].(map[string]any)["node_setup"] != "unavailable" {
					t.Fatal("installer advertised")
				}
				_, setup := p["setup"]
				if setup != (query != "") {
					t.Fatal("v1 bytes extended")
				}
			}
		}
	}
}
