package config

import (
	"encoding/json"
	"net/netip"
	"os"
	"path/filepath"
	"testing"
)

func TestSetupListenerValidation(t *testing.T) {
	s := &ControllerSecure{
		PublicOrigin: "https://controller.example", AllowedOrigins: []string{"https://controller.example"},
		ServerNames: []string{"controller.example"}, ControlListenAddress: "0.0.0.0:8444",
		ControllerURL: "https://controller.example:8444", TLSCertFile: "cert", TLSKeyFile: "key",
		CurrentKeyID: "master", KeyFiles: map[string]string{"master": "key"},
		EgressProbes: []netip.AddrPort{netip.MustParseAddrPort("192.0.2.1:8445")},
	}
	path := filepath.Join(t.TempDir(), "controller.json")
	for _, tc := range []struct {
		v2      bool
		address string
		valid   bool
	}{
		{false, "", true}, {true, "", true},
		{true, "0.0.0.0:8445", true}, {true, "127.0.0.1:8445", true}, {true, "127.0.0.1:65535", false},
		{false, "127.0.0.1:8445", false}, {true, "controller.example:8445", false},
		{true, "0.0.0.0:0", false}, {true, "0.0.0.0:65536", false}, {true, "[::]:8445", false},
		{true, "224.0.0.1:8445", false},
	} {
		s.EnableV2 = tc.v2
		s.SetupListenAddress = tc.address
		s.EnableUDPProbe = tc.address != ""
		data, err := json.Marshal(map[string]any{"secure": s})
		if err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(path, data, 0600); err != nil {
			t.Fatal(err)
		}
		if _, err := LoadController(path); (err == nil) != tc.valid {
			t.Errorf("v2=%v address=%q: %v", tc.v2, tc.address, err)
		}
	}
	s.EnableV2, s.SetupListenAddress, s.EnableUDPProbe = true, "", true
	data, _ := json.Marshal(map[string]any{"secure": s})
	if err := os.WriteFile(path, data, 0600); err != nil {
		t.Fatal(err)
	}
	if _, err := LoadController(path); err == nil {
		t.Fatal("UDP responder requires an explicit setup listen address")
	}
}
