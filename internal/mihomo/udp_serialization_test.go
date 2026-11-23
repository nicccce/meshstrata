package mihomo

import (
	"encoding/base64"
	"encoding/json"
	"testing"
)

func TestShadowsocksUDPIsExplicit(t *testing.T) {
	for _, enabled := range []bool{false, true} {
		entry := Entry{NodeID: "node", ListenerID: "listener", IdentityID: "identity", Protocol: SS2022, Address: "127.0.0.1", Port: 30000, BusinessUDP: enabled, Cipher: "2022-blake3-aes-128-gcm", Password: base64.StdEncoding.EncodeToString(make([]byte, 16))}
		cfg, expected, err := Generate([]Entry{entry}, DNS{Enable: true, EnhancedMode: "normal", DefaultNameserver: []string{"127.0.0.1"}, Nameserver: []string{"127.0.0.1"}}, "/private/kernel.sock", []string{"MATCH,REJECT"})
		if err != nil {
			t.Fatal(err)
		}
		raw, err := json.Marshal(cfg)
		if err != nil {
			t.Fatal(err)
		}
		var decoded struct {
			Listeners []map[string]json.RawMessage `json:"listeners"`
		}
		if err = json.Unmarshal(raw, &decoded); err != nil {
			t.Fatal(err)
		}
		value, ok := decoded.Listeners[0]["udp"]
		if !ok {
			t.Fatal("omitted UDP flag enables the kernel default")
		}
		var got bool
		if err = json.Unmarshal(value, &got); err != nil || got != enabled {
			t.Fatal("wire UDP flag differs from requested transport")
		}
		if !expected[0].TCP || expected[0].UDP != enabled || expected[0].BusinessUDP != enabled {
			t.Fatal("expected sockets differ from explicit UDP policy")
		}
	}
}
