package clientconfig

import (
	"bytes"
	"encoding/base64"
	"reflect"
	"strings"
	"testing"

	"github.com/nicccce/meshstrata/controller/internal/stage3"
	"github.com/nicccce/meshstrata/internal/control"
	"github.com/nicccce/meshstrata/internal/domain"
)

func TestTLSProtocolCredentialsAndProjection(t *testing.T) {
	for _, protocol := range []domain.Protocol{domain.TUIC, domain.AnyTLS} {
		t.Run(string(protocol), func(t *testing.T) {
			in, _, _ := input(t)
			e := &in.Snapshot.Entries[2]
			e.Endpoint.Protocol = protocol
			e.Endpoint.TLSLeafSHA256 = control.TLSLeafSHA256(strings.Repeat("a", 64))
			h := &e.Route.Tail.Hops[0]
			h.Endpoint.Protocol, h.Endpoint.TLSLeafSHA256 = protocol, e.Endpoint.TLSLeafSHA256
			h.NodeConfig = pin(t, "nodecfg", 2, h.Endpoint)
			repinRoute(t, e)
			key, err := stage3.GenerateProxySecret(e.Endpoint, func(b []byte) error {
				copy(b[len(b)-32:], bytes.Repeat([]byte{7}, 32))
				return nil
			})
			if err != nil || key.Password != base64.RawURLEncoding.EncodeToString(bytes.Repeat([]byte{7}, 32)) {
				t.Fatal("independent password", err)
			}
			c := &in.Secrets[2].Credential
			c.Password, c.UUID = key.Password, key.UUID
			b, _ := NewBuilder(stage3.ClientOptions{})
			full, err := b.BuildFull(in)
			if err != nil {
				t.Fatal(err)
			}
			provider, err := b.BuildProvider(in)
			if err != nil {
				t.Fatal(err)
			}
			t.Run("kernel", func(t *testing.T) { checkOfflineSyntax(t, pinnedMihomo(t), full) })
			for _, data := range [][]byte{full, provider} {
				p := decoded(t, data)["proxies"].([]any)[2].(map[string]any)
				if p["type"] != string(protocol) || p["password"] != c.Password || p["sni"] != e.Endpoint.ServerName || p["fingerprint"] != string(e.Endpoint.TLSLeafSHA256) || p["skip-cert-verify"] != false {
					t.Fatal("incorrect TLS proxy")
				}
				if protocol == domain.TUIC {
					if p["uuid"] != "00000000-0000-4000-8000-000000000000" || p["udp-relay-mode"] != "native" || p["alpn"].([]any)[0] != "h3" {
						t.Fatal("incorrect TUIC v5 options")
					}
				} else if p["uuid"] != nil || p["udp"] != false {
					t.Fatal("incorrect AnyTLS options")
				}
			}
			c.Password = in.Secrets[1].Credential.Password
			if _, err := b.BuildProvider(in); err == nil {
				t.Fatal("accepted reused password")
			}
		})
	}
}

func TestUDPOptOutKeepsExplicitDirectAndRuleOrder(t *testing.T) {
	in, _, _ := input(t)
	e := &in.Snapshot.Entries[1]
	e.Route.Tail.BusinessUDP = true
	e.Route.Verification = domain.Verified
	repinRoute(t, e)
	in.Snapshot.Preferences.DNS.Direct = []string{"https://1.1.1.1/dns-query"}
	profile(t, &in, "DOMAIN,foo.example,All-Proxies\nIP-CIDR,192.0.2.0/24,DIRECT,no-resolve\nMATCH,All-Proxies")
	b, _ := NewBuilder(stage3.ClientOptions{})
	full, err := b.BuildFull(in)
	if err != nil {
		t.Fatal(err)
	}
	f := decoded(t, full)
	if !reflect.DeepEqual(f["rules"], []any{"SUB-RULE,(NETWORK,udp)," + udpPolicy, "DOMAIN,foo.example,All-Proxies", "IP-CIDR,192.0.2.0/24,DIRECT,no-resolve", "MATCH,All-Proxies"}) {
		t.Fatal("TCP routing changed", f["rules"])
	}
	if !reflect.DeepEqual(f["sub-rules"].(map[string]any)[udpPolicy], []any{"DOMAIN,foo.example,REJECT", "IP-CIDR,192.0.2.0/24,DIRECT,no-resolve", "MATCH,REJECT"}) {
		t.Fatal("UDP allowed a proxy or changed direct policy", f["sub-rules"])
	}
	t.Run("kernel", func(t *testing.T) { checkOfflineSyntax(t, pinnedMihomo(t), full) })
}
