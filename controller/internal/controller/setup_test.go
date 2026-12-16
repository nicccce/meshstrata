package controller

import (
	"context"
	"encoding/json"
	"net/http/httptest"
	"net/netip"
	"strings"
	"testing"

	"github.com/nicccce/meshstrata/internal/config"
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

func TestNodeSetupDefaults(t *testing.T) {
	const path = "/api/v1/settings/node-setup"
	probes := []netip.AddrPort{
		netip.MustParseAddrPort("192.0.2.10:8080"),
		netip.MustParseAddrPort("[::ffff:192.0.2.10]:8080"),
		netip.MustParseAddrPort("[2001:db8::1]:80"),
	}
	for _, test := range []struct {
		probes []netip.AddrPort
		want   string
	}{
		{nil, `{"canaries":[]}`},
		{probes, `{"canaries":[{"host":"192.0.2.10","port":8080},{"host":"2001:db8::1","port":80}]}`},
	} {
		w := httptest.NewRecorder()
		setupDefaultsHandler(config.ControllerSecure{EgressProbes: test.probes}, setupAddresses).ServeHTTP(w, httptest.NewRequest("GET", path, nil))
		if w.Code != 200 || strings.TrimSpace(w.Body.String()) != test.want {
			t.Fatal(w.Code, w.Body.String())
		}
	}
}

func TestBuiltinSetupDefaults(t *testing.T) {
	cfg := config.ControllerSecure{
		PublicOrigin: "https://console.example", ControllerURL: "https://console.example:8444",
		SetupListenAddress: "0.0.0.0:8445",
		EgressProbes:       []netip.AddrPort{netip.MustParseAddrPort("192.0.2.12:8445")},
	}
	for _, test := range []struct {
		origin, endpoint, sni string
		ips                   []string
	}{
		{"https://console.example", "192.0.2.12:443", "console.example", nil},
		{"https://192.0.2.12:8443", "192.0.2.12:8443", "", nil},
		{"https://different.example:9443", "192.0.2.5:9443", "different.example", []string{"192.0.2.5"}},
		{"https://different.example", "", "different.example", []string{"192.0.2.5", "192.0.2.6"}},
	} {
		cfg.PublicOrigin = test.origin
		w := httptest.NewRecorder()
		setupDefaultsHandler(cfg, func(_ context.Context, host string) []string {
			if host != "different.example" {
				t.Fatalf("unexpected DNS lookup for %s", host)
			}
			return test.ips
		}).ServeHTTP(w, httptest.NewRequest("GET", "/api/v1/settings/node-setup", nil))
		var got setupDefaults
		if json.Unmarshal(w.Body.Bytes(), &got) != nil || !got.Builtin || got.APIEndpoint != test.endpoint || len(got.Canaries) != 1 {
			t.Fatal(w.Body.String())
		}
		if test.sni == "" {
			if got.Reality != nil {
				t.Fatal("IP cannot be used as SNI")
			}
		} else if got.Reality == nil || got.Reality.ServerName != test.sni || got.Reality.Destination != "192.0.2.12:8445" {
			t.Fatal(w.Body.String())
		}
	}
}

func TestSetupNameResolution(t *testing.T) {
	handler := resolveSetupHandler(func(_ context.Context, host string) []string {
		if host == "missing.example" {
			return nil
		}
		if host != "tls.example" {
			t.Fatal(host)
		}
		return []string{"192.0.2.4"}
	})
	for body, status := range map[string]int{
		`{"name":"TLS.example"}`: 200, `{"name":"missing.example"}`: 404,
		`{"name":"https://tls.example"}`: 400, `{"name":"127.0.0.1"}`: 400,
		`{"name":"localhost"}`: 400, `{"name":"tls.example","port":443}`: 400,
		`{"name":"tls.example","name":"other.example"}`: 400,
	} {
		req := httptest.NewRequest("POST", "/api/v1/settings/node-setup/resolve", strings.NewReader(body))
		req.Header.Set("Content-Type", "application/json")
		w := httptest.NewRecorder()
		handler.ServeHTTP(w, req)
		if w.Code != status || status == 200 && strings.TrimSpace(w.Body.String()) != `{"addresses":["192.0.2.4"]}` {
			t.Fatal(body, w.Code, w.Body.String())
		}
	}
}
