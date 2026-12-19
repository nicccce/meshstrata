// Package clientconfig projects authorized entry snapshots into Mihomo config.
// Generation has no I/O or clock.
package clientconfig

import (
	"encoding/json"
	"net/netip"
	"strconv"
	"strings"
	"unicode"
	"unicode/utf8"

	"github.com/nicccce/meshstrata/controller/internal/clientdns"
	"github.com/nicccce/meshstrata/controller/internal/rules/rulespec"
	"github.com/nicccce/meshstrata/controller/internal/stage3"
	"github.com/nicccce/meshstrata/internal/control"
	"github.com/nicccce/meshstrata/internal/domain"
)

type Builder struct{}

var _ stage3.ClientBuilder = (*Builder)(nil)

func NewBuilder(stage3.ClientOptions) (*Builder, error) { return &Builder{}, nil }

const (
	limitedCoverage = domain.ErrorCode("LIMITED_COVERAGE")
	dnsNotInferred  = domain.ErrorCode("DNS_EGRESS_NOT_INFERRED")
	egressNotProven = domain.ErrorCode("DNS_TERMINAL_EGRESS_NOT_CHECKED")
	entryPending    = domain.ErrorCode("ENTRY_NOT_CONFIRMED")
)

type fields = map[string]any

type group struct {
	Name            string   `json:"name"`
	Type            string   `json:"type"`
	Proxies         []string `json:"proxies"`
	DefaultSelected string   `json:"default-selected,omitempty"`
	URL             string   `json:"url,omitempty"`
	Interval        int      `json:"interval,omitempty"`
	Tolerance       int      `json:"tolerance,omitempty"`
	EmptyFallback   string   `json:"empty-fallback"`
	DisableUDP      bool     `json:"disable-udp"`
	ids             []domain.ID
}

type plan struct {
	preview  stage3.Preview
	groups   []group
	routes   map[domain.ID]string
	names    map[string]int
	extras   map[string]inlineProvider
	dns      dnsConfig
	udpRules []string
}

func failure(path string, code domain.ErrorCode) *domain.Problem {
	return &domain.Problem{Code: code, Fields: []domain.FieldError{{Path: path, Code: code}}}
}

func (p *plan) issue(path string, r stage3.RuleLine, code domain.ErrorCode) {
	p.preview.Issues = append(p.preview.Issues, stage3.Issue{Path: path, Line: r.Line, Column: r.Column, Code: code})
}

func (p *plan) block(path string, r stage3.RuleLine, code domain.ErrorCode) error {
	p.issue(path, r, code)
	return failure(path, code)
}

func (b *Builder) Preview(s stage3.ClientSnapshot) (stage3.Preview, error) {
	p, err := compile(s, true)
	return p.preview, err
}

func validateEntry(e stage3.EntryView, draft bool) bool {
	digest, err := stage3.RouteDigest(e.Route)
	if !e.ID.Valid() || !e.Route.Pin.Valid() || err != nil || digest != e.Route.Pin.Digest ||
		e.RevokedAt != nil || e.Cleanup != "none" && !(draft && e.Cleanup == "") {
		return false
	}
	if e.Sync != "confirmed" {
		if !draft || e.Sync != "pending" {
			return false
		}
		if e.Endpoint == (control.ProxyEndpoint{}) {
			return true
		}
	} else if !e.IdentityID.Valid() || !e.Generation.Valid() || e.ExpiresAt.IsZero() {
		return false
	}
	pinned := e.Route.Tail.Hops[0].Endpoint
	pinned.Port = e.Endpoint.Port
	return pinned == e.Endpoint && e.Endpoint.Valid()
}

func proxyName(e stage3.EntryView) string { return "Entry-" + string(e.ID) }

const (
	automatic = "自动选择"
	failover  = "故障转移"
	probeURL  = "https://www.gstatic.com/generate_204"
)

// Older subscriptions have neither extension. Preserve their stable entry
// identifiers and selector layout until they opt in to either feature.
func clientDefaults(prefs stage3.ClientPreferences) bool {
	return prefs.AutoSelect || len(prefs.DNS.Direct) > 0
}

// Only use labels that work as both Mihomo rule targets and DNS fragments.
// Reserved names, duplicate labels and punctuation cannot shadow an outbound.
func displayProxy(e stage3.EntryView, used map[string]bool) string {
	label := strings.Trim(strings.Map(func(r rune) rune {
		if unicode.IsLetter(r) || unicode.IsDigit(r) || strings.ContainsRune("._-", r) {
			return r
		}
		return '-'
	}, e.Name), "-")
	switch strings.ToUpper(label) {
	case "", "GLOBAL", "DIRECT", "PROXY", "REJECT", "REJECT-DROP", "PASS", "COMPATIBLE", "ALL-PROXIES", "DNS", "DEFAULT", automatic, failover:
		label = "Route-" + label
	}
	if strings.HasPrefix(label, "Exit-") || strings.HasPrefix(label, "Entry-") {
		label = "Route-" + label
	}
	if used[label] {
		label += "-" + string(e.ID[len(e.ID)-8:])
		if used[label] {
			return proxyName(e)
		}
	}
	return label
}

func (p *plan) automaticGroups(selected domain.ID) {
	main := &p.groups[0]
	members := main.Proxies
	main.Proxies = append([]string{automatic, failover, "DIRECT"}, members...)
	if selected == "" {
		main.DefaultSelected = automatic
	}
	test := group{Name: automatic, Type: "url-test", Proxies: members, URL: probeURL, Interval: 300, Tolerance: 50, EmptyFallback: "REJECT", DisableUDP: main.DisableUDP}
	backup := test
	backup.Name, backup.Type, backup.Tolerance = failover, "fallback", 0
	p.groups = append(p.groups, test, backup)
}

func validName(n string) bool {
	if n == "" || len(n) > 128 || strings.TrimSpace(n) != n || !utf8.ValidString(n) ||
		strings.ContainsFunc(n, func(r rune) bool {
			return unicode.IsControl(r) || unicode.In(r, unicode.Cf, unicode.Zl, unicode.Zp)
		}) {
		return false
	}

	return true
}

func compile(s stage3.ClientSnapshot, draft bool) (*plan, error) {
	p := &plan{groups: []group{}, routes: map[domain.ID]string{}, names: map[string]int{}}
	noRule := stage3.RuleLine{}
	block := func(path string, code domain.ErrorCode) (*plan, error) {
		return p, p.block(path, noRule, code)
	}
	if !s.SubscriptionID.Valid() || !s.Revision.Valid() {
		return block("/subscription", domain.InvalidArgument)
	}
	if !rulespec.ValidateProfile(s.Profile) {
		return block("/profile", domain.InvalidArgument)
	}
	if len(s.Entries) == 0 || len(s.Entries) > stage3.MaxSubscriptionEntries {
		return block("/entries", domain.InvalidArgument)
	}
	opts := s.Preferences
	if opts.Mode != "" && opts.Mode != "tun" && opts.Mode != "system_proxy" {
		return block("/preferences/mode", domain.InvalidArgument)
	}
	if opts.Mode == "system_proxy" {
		p.issue("/preferences/mode", noRule, limitedCoverage)
		if opts.BusinessUDP {
			return block("/preferences/business_udp", domain.NotImplemented)
		}
	}
	if opts.IPv6 { // ClientSnapshot lacks IPv6 target and client capability evidence.
		return block("/preferences/ipv6", domain.NotImplemented)
	}
	if opts.AutoSelect && !opts.AllRoutesGroup {
		return block("/preferences/all_routes_group", domain.InvalidArgument)
	}
	if opts.AllRoutesGroup {
		p.names[stage3.AllProxies] = 0
		p.groups = append(p.groups, newGroup(stage3.AllProxies, opts.BusinessUDP))
	}
	seenID, identities, labels, endpoints := map[domain.ID]bool{}, map[domain.ID]bool{}, map[string]bool{}, map[string]bool{}
	type exit struct {
		policy    control.Pin
		node      domain.ID
		isDefault bool
	}
	exits := map[string]exit{}
	customEgress := false
	for i, e := range s.Entries {
		path := "/entries/" + strconv.Itoa(i)
		if !validateEntry(e, draft) || seenID[e.ID] || e.IdentityID != "" && identities[e.IdentityID] ||
			p.routes[e.Route.Pin.ID] != "" || !validName(e.Name) {
			return block(path, domain.InvalidArgument)
		}
		name := proxyName(e)
		if clientDefaults(opts) {
			name = displayProxy(e, labels)
		}
		seenID[e.ID], identities[e.IdentityID], labels[name] = true, true, true
		p.routes[e.Route.Pin.ID] = name
		p.preview.ProxyLabels = append(p.preview.ProxyLabels, stage3.ProxyLabel{Name: name, DisplayName: e.Name, EntryID: e.ID})
		endpoint := e.Endpoint
		if e.Sync != "confirmed" {
			p.issue(path, noRule, entryPending)
			if endpoint == (control.ProxyEndpoint{}) {
				endpoint = e.Route.Tail.Hops[0].Endpoint
			}
		} else {
			addr := endpoint.Host + ":" + strconv.Itoa(int(endpoint.Port))
			if endpoints[addr] {
				return block(path+"/endpoint", domain.InvalidArgument)
			}
			endpoints[addr] = true
		}
		if ip, err := netip.ParseAddr(endpoint.Host); err == nil {
			if !ip.Is4() || !clientdns.ValidIP(ip) {
				return block(path+"/endpoint", domain.InvalidArgument)
			}
		} else if d, ok := rulespec.CanonicalDomain(endpoint.Host); !ok || d != endpoint.Host {
			return block(path+"/endpoint", domain.InvalidArgument)
		}
		tail := e.Route.Tail
		// A pending entry can be previewed before its listener exists. Both
		// download formats require positive evidence for the actual identity.
		pending := draft && e.Sync == "pending" && e.Route.Verification == domain.NotChecked
		if opts.BusinessUDP && (!tail.BusinessUDP || !pending && e.Route.Verification != domain.Verified) {
			return block(path+"/business_udp", domain.InvalidArgument)
		}
		if opts.AllRoutesGroup {
			p.groups[0].add(e.ID, name)
		}
		terminal := tail.Hops[len(tail.Hops)-1].NodeID
		policy := tail.Egress.ID
		if e.Route.EgressIsDefault {
			policy = ""
		} else {
			customEgress = true
		}
		name, err := stage3.ExitGroupName(terminal, policy)
		if err != nil {
			return block(path, domain.InvalidArgument)
		}
		current := exit{tail.Egress, terminal, e.Route.EgressIsDefault}
		if previous, ok := exits[name]; ok && previous != current {
			return block(path+"/route/egress", domain.RevisionConflict)
		}
		exits[name] = current
		if opts.GroupByExit {
			n, ok := p.names[name]
			if !ok {
				n = len(p.groups)
				p.names[name] = n
				p.groups = append(p.groups, newGroup(name, opts.BusinessUDP))
			}
			p.groups[n].add(e.ID, p.routes[e.Route.Pin.ID])
		}
	}
	if customEgress {
		p.issue("/entries", noRule, egressNotProven)
	}
	for name := range labels {
		if _, ok := p.names[name]; ok {
			return block("/entries/name", domain.InvalidArgument)
		}
	}
	if len(opts.Selections) > len(p.groups) {
		return block("/preferences/selections", domain.InvalidArgument)
	}
	selected := map[string]domain.ID{}
	for i, c := range opts.Selections {
		if _, ok := p.names[c.Name]; !ok || selected[c.Name] != "" || !c.SelectedEntryID.Valid() {
			return block("/preferences/selections/"+strconv.Itoa(i), domain.InvalidArgument)
		}
		selected[c.Name] = c.SelectedEntryID
	}
	for i := range p.groups {
		g := &p.groups[i]
		chosen := selected[g.Name]
		if len(g.ids) == 0 {
			return block("/groups", domain.InvalidArgument)
		}
		if chosen == "" {
			chosen = g.ids[0]
		}
		for j, id := range g.ids {
			if id == chosen {
				g.DefaultSelected = g.Proxies[j]
			}
		}
		if g.DefaultSelected == "" {
			return block("/preferences/selections", domain.InvalidArgument)
		}
		if !opts.AutoSelect || i != 0 || selected[g.Name] != "" {
			p.preview.Groups = append(p.preview.Groups, stage3.GroupChoice{Name: g.Name, SelectedEntryID: chosen})
		}
	}
	if opts.AutoSelect {
		p.automaticGroups(selected[stage3.AllProxies])
	} else if opts.AllRoutesGroup && clientDefaults(opts) {
		p.groups[0].Proxies = append(p.groups[0].Proxies, "DIRECT")
	}
	p.preview.ClientGroups = []stage3.ClientGroup{}
	for _, g := range p.groups {
		p.preview.ClientGroups = append(p.preview.ClientGroups, stage3.ClientGroup{Name: g.Name, Type: g.Type, Proxies: g.Proxies, DefaultSelected: g.DefaultSelected})
	}
	if err := p.compileRules(s); err != nil {
		return p, err
	}
	return p, nil
}

func newGroup(name string, udp bool) group {
	return group{Name: name, Type: "select", EmptyFallback: "REJECT", DisableUDP: !udp}
}

func (g *group) add(id domain.ID, name string) {
	g.Proxies, g.ids = append(g.Proxies, name), append(g.ids, id)
}

func (p *plan) target(t stage3.RuleTarget) (string, bool) {
	if t.Builtin != "" {
		return t.Builtin, true
	}
	if t.RouteID != "" {
		name, ok := p.routes[t.RouteID]
		return name, ok
	}
	_, ok := p.names[t.Group]
	return t.Group, ok
}

func project(input stage3.GenerationInput) (*plan, []fields, error) {
	if err := stage3.ValidateGenerationBinding(input); err != nil {
		return nil, nil, err
	}
	p, err := compile(input.Snapshot, false)
	if err != nil {
		return nil, nil, err
	}
	out := make([]fields, 0, len(input.Secrets))
	seen := map[string]bool{}
	for i, s := range input.Secrets {
		e, c := input.Snapshot.Entries[i], s.Credential
		for _, secret := range []string{c.Password, strings.ToLower(c.UUID)} {
			if secret == "" {
				continue
			}
			if seen[secret] {
				return nil, nil, failure("/entries/"+strconv.Itoa(i)+"/credential", domain.InvalidArgument)
			}
			seen[secret] = true
		}
		q := e.Endpoint
		udp := input.Snapshot.Preferences.BusinessUDP
		proxy := fields{"name": p.preview.ProxyLabels[i].Name, "server": q.Host, "port": q.Port, "ip-version": "ipv4"}
		switch q.Protocol {
		case domain.SS2022:
			proxy["type"], proxy["cipher"], proxy["password"], proxy["udp"] = "ss", q.Cipher, c.Password, udp
		case domain.Trojan, domain.AnyTLS:
			proxy["type"], proxy["sni"], proxy["password"], proxy["udp"] = string(q.Protocol), q.ServerName, c.Password, udp
			proxy["skip-cert-verify"] = false
		case domain.VLESS:
			proxy["type"], proxy["servername"], proxy["uuid"], proxy["udp"] = "vless", q.ServerName, c.UUID, udp
			proxy["network"], proxy["tls"], proxy["flow"] = "tcp", true, "xtls-rprx-vision"
			proxy["client-fingerprint"], proxy["skip-cert-verify"] = "chrome", false
			proxy["reality-opts"] = fields{"public-key": q.RealityPublicKey, "short-id": q.ShortID}
		case domain.Hysteria2, domain.TUIC:
			proxy["type"], proxy["sni"], proxy["password"], proxy["skip-cert-verify"] = string(q.Protocol), q.ServerName, c.Password, false
			// QUIC is the outer transport even when rules reject inner UDP.
			if q.Protocol == domain.TUIC {
				proxy["uuid"], proxy["alpn"], proxy["udp-relay-mode"] = c.UUID, []string{"h3"}, "native"
			}
		}
		if q.TLSLeafSHA256 != "" {
			proxy["fingerprint"] = string(q.TLSLeafSHA256)
		}
		out = append(out, proxy)
	}
	return p, out, nil
}

func (b *Builder) BuildFull(input stage3.GenerationInput) (stage3.FullConfig, error) {
	p, proxies, err := project(input)
	if err != nil {
		return nil, err
	}
	defaults := clientDefaults(input.Snapshot.Preferences)
	c := fields{"mode": "rule", "ipv6": false, "allow-lan": false, "dns": p.dns, "proxies": proxies,
		"rules": p.preview.Rules, "proxy-groups": p.groups, "profile": fields{"store-selected": defaults, "store-fake-ip": false}}
	if defaults {
		c["mixed-port"], c["bind-address"] = 7890, "127.0.0.1"
		c["unified-delay"], c["tcp-concurrent"], c["log-level"] = true, true, "info"
	}
	if len(p.extras) != 0 {
		c["rule-providers"] = p.extras
	}
	if len(p.udpRules) != 0 {
		c["sub-rules"] = fields{udpPolicy: p.udpRules}
	}
	if input.Snapshot.Preferences.Mode == "system_proxy" {
		c["mixed-port"], c["tun"] = 7890, fields{"enable": false}
	} else {
		c["tun"] = fields{"enable": true, "stack": "mixed", "auto-route": true, "auto-detect-interface": true,
			"dns-hijack": []string{"any:53", "tcp://any:53"}}
	}
	buf, err := render(c)
	return stage3.FullConfig(buf), err
}

func (b *Builder) BuildProvider(input stage3.GenerationInput) (stage3.ProxyProvider, error) {
	_, proxies, err := project(input)
	if err != nil {
		return nil, err
	}
	buf, err := render(fields{"proxies": proxies})
	return stage3.ProxyProvider(buf), err
}

// JSON is the restricted YAML representation accepted by B03's pinned parser.
func render(config fields) ([]byte, error) {
	out, err := json.Marshal(config)
	if err != nil {
		return nil, failure("/config", "INTERNAL_ERROR")
	}
	if len(out) > stage3.MaxConfigBytes {
		return nil, failure("/config", domain.InvalidArgument)
	}
	return out, nil
}
