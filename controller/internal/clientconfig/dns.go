package clientconfig

import (
	"fmt"

	"github.com/nicccce/meshstrata/controller/internal/clientdns"
	"github.com/nicccce/meshstrata/controller/internal/stage3"
	"github.com/nicccce/meshstrata/internal/domain"
)

const dnsPath = "/preferences/dns"
const udpPolicy = "meshstrata-udp"

type dnsConfig struct {
	Enable         bool                `json:"enable"`
	IPv6           bool                `json:"ipv6"`
	EnhancedMode   string              `json:"enhanced-mode"`
	RespectRules   bool                `json:"respect-rules"`
	UseSystemHosts bool                `json:"use-system-hosts"`
	UseHosts       bool                `json:"use-hosts"`
	PreferH3       bool                `json:"prefer-h3"`
	FakeIPRange    string              `json:"fake-ip-range,omitempty"`
	Direct         []string            `json:"direct-nameserver,omitempty"`
	FakeIPFilter   []string            `json:"fake-ip-filter"`
	Bootstrap      []string            `json:"default-nameserver"`
	ProxyServers   []string            `json:"proxy-server-nameserver"`
	Business       []string            `json:"nameserver"`
	Policy         map[string][]string `json:"nameserver-policy,omitempty"`
	Fallback       []string            `json:"fallback"`
}

type inlineProvider struct {
	Type     string   `json:"type"`
	Behavior string   `json:"behavior"`
	Payload  []string `json:"payload"`
}

func (p *plan) compileRules(s stage3.ClientSnapshot) error {
	noRule := stage3.RuleLine{}
	prefs := s.Preferences
	in := prefs.DNS
	if field := clientdns.InvalidField(in); field != "" {
		return p.block(dnsPath+"/"+field, noRule, domain.InvalidArgument)
	}
	p.dns = dnsConfig{Enable: true, EnhancedMode: "fake-ip",
		Bootstrap: append([]string(nil), in.Bootstrap...), FakeIPFilter: []string{}, Fallback: []string{},
		Policy: map[string][]string{}}
	if clientDefaults(prefs) {
		p.dns.UseHosts = true
		p.dns.FakeIPRange = "198.18.0.1/16"
		p.dns.FakeIPFilter = []string{"+.lan", "+.local", "+.localhost", "+.test", "localhost.ptlogin2.qq.com",
			"+.stun.*.*", "+.stun.*.*.*", "+.stun.*.*.*.*", "*.srv.nintendo.net", "+.stun.playstation.net",
			"xbox.*.*.microsoft.com", "*.*.xboxlive.com", "+.msftncsi.com", "+.msftconnecttest.com"}
	}
	for _, server := range in.ProxyServers {
		if clientdns.Numeric(server) {
			server = "udp://" + server
		}
		p.dns.ProxyServers = append(p.dns.ProxyServers, server+"#DIRECT")
	}
	p.extras = map[string]inlineProvider{}
	setDomains := map[domain.ID][]string{}
	for _, set := range s.Profile.Spec.Sets {
		setDomains[set.Pin.ID] = set.Spec.Domains
	}
	mapped := map[string][]string{}
	upstreams := func(target string) []string {
		if a, ok := mapped[target]; ok {
			return a
		}
		servers := in.Business
		if target == "DIRECT" && len(in.Direct) > 0 {
			servers = in.Direct
		}
		a := make([]string, len(servers))
		for i, server := range servers {
			a[i] = server + "#" + target
		}
		mapped[target] = a
		return a
	}
	if len(in.Direct) > 0 {
		p.dns.Direct = upstreams("DIRECT")
	}
	// Mihomo's DNS trie uses the most specific match. When domain rules
	// have different destinations, ordered providers preserve the traffic
	// rules' first-match semantics, including keywords and pinned sets.
	ordered := needsOrderedDNS(s.Profile.Spec.Rules)
	// A subscription can opt out on a UDP-capable route. Some transports
	// always accept UDP, and Mihomo can skip a disabled proxy and continue
	// to a later DIRECT rule. Preserve the same first match, replacing only
	// proxy targets with REJECT. Keep legacy TCP-only profiles unchanged.
	guardUDP := false
	for _, entry := range s.Entries {
		guardUDP = guardUDP || !prefs.BusinessUDP && entry.Route.Tail.BusinessUDP
	}
	if guardUDP {
		p.preview.Rules = append(p.preview.Rules, "SUB-RULE,(NETWORK,udp),"+udpPolicy)
	}
	sets := map[string]string{}
	var lastTarget, lastProvider string
	for i, r := range s.Profile.Spec.Rules {
		t, ok := p.target(r.Target)
		if !ok {
			return p.block("/profile/rules", r, domain.NotFound)
		}
		predicate := r.Kind + "," + r.Value
		switch r.Kind {
		case "IP-CIDR", "IP-CIDR6", "GEOIP", "DST-PORT", "SRC-PORT", "NETWORK":
			// These predicates apply to connections. They cannot select a
			// resolver before the address, port or protocol is known.
			p.issue("/profile/rules", r, dnsNotInferred)
		case "MATCH":
			p.dns.Business = upstreams(t)
			predicate = "MATCH"
		case "RULE-SET":
			name, seen := sets[r.Value]
			if !seen {
				name = "b07_set_" + r.Value
				if ordered {
					name = dnsProvider(i)
				}
				sets[r.Value] = name
				p.extras[name] = inlineProvider{"inline", "domain", append([]string(nil), setDomains[r.DomainSet.ID]...)}
				p.dns.Policy["rule-set:"+name] = upstreams(t)
				lastProvider = ""
			}
			predicate = "RULE-SET," + name
		case "DOMAIN", "DOMAIN-SUFFIX", "DOMAIN-KEYWORD", "GEOSITE":
			key, behavior := r.Value, "domain"
			if r.Kind == "DOMAIN-SUFFIX" {
				key = "+." + key
			} else if r.Kind == "DOMAIN-KEYWORD" || r.Kind == "GEOSITE" {
				key, behavior = r.Kind+","+r.Value, "classical"
			}
			if !ordered && behavior == "domain" {
				p.dns.Policy[key] = upstreams(t)
			} else {
				// Batch adjacent predicates without reordering across targets.
				if lastTarget != t || p.extras[lastProvider].Behavior != behavior {
					lastProvider, lastTarget = dnsProvider(i), t
					p.extras[lastProvider] = inlineProvider{Type: "inline", Behavior: behavior}
					p.dns.Policy["rule-set:"+lastProvider] = upstreams(t)
				}
				provider := p.extras[lastProvider]
				provider.Payload = append(provider.Payload, key)
				p.extras[lastProvider] = provider
			}
		}
		suffix := ""
		if r.NoResolve {
			suffix = ",no-resolve"
		}
		p.preview.Rules = append(p.preview.Rules, predicate+","+t+suffix)
		if guardUDP {
			udpTarget := "REJECT"
			if t == "DIRECT" {
				udpTarget = "DIRECT"
			}
			p.udpRules = append(p.udpRules, predicate+","+udpTarget+suffix)
		}
	}
	return nil
}

// encoding/json orders map keys lexically. Keep policy keys in source order
// even when there are more than ten providers.
func dnsProvider(index int) string { return fmt.Sprintf("b07_dns_%05d", index) }

func needsOrderedDNS(rules []stage3.RuleLine) bool {
	var first stage3.RuleTarget
	for _, r := range rules {
		switch r.Kind {
		case "DOMAIN", "DOMAIN-SUFFIX", "DOMAIN-KEYWORD", "GEOSITE", "RULE-SET":
			if first != (stage3.RuleTarget{}) && r.Target != first {
				return true
			}
			first = r.Target
		}
	}
	return false
}
