package control

import (
	"bytes"
	"encoding/json"
	"errors"
	"io"
	"net"
	"net/netip"
	"reflect"
	"strconv"
	"strings"
	"time"

	"github.com/nicccce/meshstrata/internal/domain"
)

// The marker distinguishes the bounded echo check from a TLS ClientHello on
// the same port. External TCP echo services still receive exactly 64 bytes.
const SetupProbePrefix = "MSPROBE1"
const SetupProbeSize = 64

const SetupContract = "meshstrata.setup.v1"
const SubprotocolV2Setup = "meshstrata.control.v2.setup-v1"

var ErrSetup = errors.New("SETUP_REPORT_MISMATCH")

type SetupDNS struct {
	Bootstrap []string `json:"bootstrap"`
	Resolvers []string `json:"resolvers"`
	IPv6      bool     `json:"ipv6"`
}
type SetupCanary struct {
	Host string `json:"host"`
	Port uint16 `json:"port"`
}
type SetupChoices struct {
	Protocol           domain.Protocol `json:"protocol"`
	ListenAddress      string          `json:"listen_address"`
	RequestedPort      uint16          `json:"requested_port"`
	PoolFirst          uint16          `json:"pool_first"`
	PoolLast           uint16          `json:"pool_last"`
	AdvertiseHost      string          `json:"advertise_host"`
	RealityDestination string          `json:"reality_destination"`
	ServerNames        []string        `json:"server_names"`
	DNS                SetupDNS        `json:"dns"`
	Canary             SetupCanary     `json:"canary"`
	AllowedNextNodes   []domain.ID     `json:"allowed_next_nodes"`
}

func (c SetupChoices) Valid() bool {
	ip, e := netip.ParseAddr(c.ListenAddress)
	if e != nil || !ip.Is4() || ip.IsMulticast() || ip.String() != c.ListenAddress || c.Protocol != domain.VLESS || c.PoolFirst == 0 || c.PoolLast < c.PoolFirst || int(c.PoolLast)-int(c.PoolFirst) > 1023 || c.RequestedPort != 0 && (c.RequestedPort < c.PoolFirst || c.RequestedPort > c.PoolLast) || c.DNS.IPv6 || c.AllowedNextNodes == nil || len(c.AllowedNextNodes) > 8 || len(c.ServerNames) < 1 || len(c.ServerNames) > 8 {
		return false
	}
	if _, ok := dialIP(c.AdvertiseHost); !ok && !DomainName(c.AdvertiseHost) {
		return false
	}
	host, port, e := net.SplitHostPort(c.RealityDestination)
	n, pe := strconv.Atoi(port)
	if e != nil || pe != nil || n < 1 || n > 65535 || strconv.Itoa(n) != port {
		return false
	}
	if _, ok := dialIP(host); !ok {
		return false
	}
	seen := map[string]bool{}
	for _, s := range c.ServerNames {
		if !DomainName(s) || seen[s] {
			return false
		}
		seen[s] = true
	}
	if len(c.DNS.Bootstrap) < 1 || len(c.DNS.Bootstrap) > 8 || len(c.DNS.Resolvers) < 1 || len(c.DNS.Resolvers) > 8 {
		return false
	}
	for _, s := range c.DNS.Bootstrap {
		if _, ok := dialIP(s); !ok {
			return false
		}
	}
	for _, s := range c.DNS.Resolvers {
		if !resolverValid(s) {
			return false
		}
	}
	// A requires an explicit numeric canary; B may add an approved resolving UI.
	if _, ok := dialIP(c.Canary.Host); !ok || c.Canary.Port == 0 {
		return false
	}
	ids := map[domain.ID]bool{}
	for _, id := range c.AllowedNextNodes {
		if !id.Valid() || ids[id] {
			return false
		}
		ids[id] = true
	}
	return true
}

type SetupPlan struct {
	Contract     string          `json:"contract"`
	NodeID       domain.ID       `json:"node_id"`
	NodeRevision domain.Revision `json:"node_revision"`
	Plan         Pin             `json:"plan"`
	ExpiresAt    time.Time       `json:"expires_at"`
	Choices      SetupChoices    `json:"choices"`
}

func (p SetupPlan) Valid() bool {
	d, e := ComponentDigest(p.Choices)
	return e == nil && p.Contract == SetupContract && p.NodeID.Valid() && p.NodeRevision.Valid() && p.Plan.Valid() && p.Plan.Digest == d && !p.ExpiresAt.IsZero() && p.Choices.Valid()
}

type SetupReality struct {
	Material LocalMaterial `json:"material"`
	Pubkey   string        `json:"pubkey"`
	ShortIDs []string      `json:"short_ids"`
}
type SetupReport struct {
	Contract              string               `json:"contract"`
	Plan                  Pin                  `json:"plan"`
	Report                Pin                  `json:"report"`
	NodeRevision          domain.Revision      `json:"node_revision"`
	ApprovedChoicesDigest string               `json:"approved_choices_digest"`
	Reality               SetupReality         `json:"reality"`
	EndpointPublic        ProxyEndpoint        `json:"endpoint_public"`
	ApprovedDNS           DNSInput             `json:"approved_dns"`
	ApprovedSockets       []PinnedSocketSpecV2 `json:"approved_sockets"`
	TopologyDigest        string               `json:"topology_digest"`
	Canary                SetupCanary          `json:"canary"`
	CreatedAt             time.Time            `json:"created_at"`
}

// The report digest excludes its own Pin; report ID/revision remain separately fenced.
func (r SetupReport) Digest() (string, error) { r.Report = Pin{}; return ComponentDigest(r) }
func (r SetupReport) Valid() bool {
	d, e := r.Digest()
	if e != nil || d != r.Report.Digest || r.Contract != SetupContract || !r.Plan.Valid() || !r.Report.Valid() || !r.NodeRevision.Valid() || !digestPattern.MatchString(r.ApprovedChoicesDigest) || !digestPattern.MatchString(r.TopologyDigest) || r.CreatedAt.IsZero() || !setupEndpointValid(r.EndpointPublic) || r.EndpointPublic.Protocol != domain.VLESS || !r.Reality.Material.ID.Valid() || r.Reality.Material.Purpose != "reality_private_key" || r.Reality.Pubkey != r.EndpointPublic.RealityPublicKey || len(r.Reality.ShortIDs) != 1 || r.Reality.ShortIDs[0] != r.EndpointPublic.ShortID || len(r.ApprovedSockets) != 1 {
		return false
	}
	return true
}

// Candidate is reconstructed from the approved public choices and local public key.
// Canonical IDs are stable for this plan. Socket digest is of SocketSpec, never node revision.
func SetupCandidate(p SetupPlan, reality SetupReality) (DNSInput, []PinnedSocketSpecV2, ProxyEndpoint, error) {
	if !p.Valid() || !reality.Material.ID.Valid() || reality.Material.Purpose != "reality_private_key" || len(reality.ShortIDs) != 1 {
		return DNSInput{}, nil, ProxyEndpoint{}, ErrSetup
	}
	c := p.Choices
	suffix := string(p.Plan.ID)[len(string(p.Plan.ID))-32:]
	// DNS inventory is versioned per node; the server allocates Plan.Revision
	// from desired and observed DNS history. A reapproved plan cannot reuse an
	// already observed DNS revision with different content. Socket IDs stay distinct.
	dns := DNSInput{Pin: Pin{ID: domain.ID("dns_" + suffix), Revision: p.Plan.Revision}, Bootstrap: c.DNS.Bootstrap, Resolvers: c.DNS.Resolvers, IPv6: false}
	dns.Pin.Digest, _ = ComponentDigest(DNSPolicy{Bootstrap: dns.Bootstrap, Resolvers: dns.Resolvers, IPv6: false})
	spec := SocketSpec{Address: c.ListenAddress, RequestedPort: c.RequestedPort, Transport: "tcp", RealityKey: &reality.Material, RealityDestination: c.RealityDestination, ServerNames: c.ServerNames, ShortIDs: reality.ShortIDs}
	pin := Pin{ID: domain.ID("socket_" + suffix), Revision: 1}
	pin.Digest, _ = ComponentDigest(spec)
	ep := ProxyEndpoint{Host: c.AdvertiseHost, Port: c.RequestedPort, Protocol: domain.VLESS, ServerName: c.ServerNames[0], RealityPublicKey: reality.Pubkey, ShortID: reality.ShortIDs[0]}
	// Zero remains a pool intent in public candidates; use a nonzero value only for validation.
	valid := ep
	if valid.Port == 0 {
		valid.Port = c.PoolFirst
	}
	if !valid.Valid() {
		return DNSInput{}, nil, ProxyEndpoint{}, ErrSetup
	}
	return dns, []PinnedSocketSpecV2{{Protocol: domain.VLESS, Pin: pin, Spec: spec, PoolFirst: c.PoolFirst, PoolLast: c.PoolLast}}, ep, nil
}
func (r SetupReport) Matches(p SetupPlan) bool {
	dns, socks, ep, e := SetupCandidate(p, r.Reality)
	return e == nil && r.Valid() && r.Plan == p.Plan && r.NodeRevision == p.NodeRevision && r.ApprovedChoicesDigest == p.Plan.Digest && reflect.DeepEqual(dns, r.ApprovedDNS) && reflect.DeepEqual(socks, r.ApprovedSockets) && reflect.DeepEqual(ep, r.EndpointPublic) && r.Canary == p.Choices.Canary
}

type SetupReceipt struct {
	Contract string `json:"contract"`
	Plan     Pin    `json:"plan"`
	Report   Pin    `json:"report"`
	State    string `json:"state"`
	Code     string `json:"code,omitempty"`
}
type SetupSession struct {
	SessionV2
	SetupReport  *SetupReport  `json:"setup_report,omitempty"`
	SetupReceipt *SetupReceipt `json:"setup_receipt,omitempty"`
}

func (m SetupSession) Validate(node domain.ID) error {
	if m.Type != "setup_report" && m.Type != "setup_receipt" {
		if m.SetupReport != nil || m.SetupReceipt != nil {
			return ErrSetup
		}
		return m.SessionV2.Validate(node)
	}
	if m.Version != 2 || !node.Valid() || m.NodeID != node || !m.SessionID.Valid() || !m.MessageID.Valid() || m.SentAt.IsZero() || m.RecoveryFormat != 0 || m.Command != nil || m.Result != nil || m.Receipt != nil || m.Hello != nil || m.ObservationRequest != nil || m.ObservationReport != nil {
		return ErrSetup
	}
	if m.Type == "setup_report" && m.SetupReport != nil && m.SetupReceipt == nil && m.SetupReport.Valid() {
		return nil
	}
	if m.Type == "setup_receipt" && m.SetupReport == nil && m.SetupReceipt != nil {
		r := m.SetupReceipt
		if r.Contract == SetupContract && r.Plan.Valid() && r.Report.Valid() && (r.State == "accepted" && r.Code == "" || r.State == "rejected" && (r.Code == "SETUP_PLAN_STALE" || r.Code == "SETUP_REPORT_MISMATCH")) {
			return nil
		}
	}
	return ErrSetup
}
func DecodeSetupSession(b []byte, node domain.ID) (SetupSession, error) {
	var header struct {
		Type string `json:"type"`
	}
	if len(b) > MaxMessageBytes || !UniqueJSON(b) || json.Unmarshal(b, &header) != nil {
		return SetupSession{}, ErrSetup
	}
	if header.Type != "setup_report" && header.Type != "setup_receipt" {
		// Existing v2 payloads include netip types with text JSON encodings. Preserve
		// the original strict decoder and validation for these unchanged messages.
		m, e := DecodeSessionV2(b, node)
		return SetupSession{SessionV2: m}, e
	}
	var m SetupSession
	if DecodeSetupJSON(b, &m) != nil {
		return m, ErrSetup
	}
	return m, m.Validate(node)
}

// New setup boundaries reject case-folded/absent fields and null scalar values,
// in addition to unknown and recursively duplicated JSON fields.
func DecodeSetupJSON(b []byte, v any) error {
	if !UniqueJSON(b) {
		return ErrSetup
	}
	d := json.NewDecoder(bytes.NewReader(b))
	d.DisallowUnknownFields()
	if d.Decode(v) != nil || d.Decode(new(any)) != io.EOF {
		return ErrSetup
	}
	var raw any
	d = json.NewDecoder(bytes.NewReader(b))
	d.UseNumber()
	if d.Decode(&raw) != nil || !setupShape(raw, reflect.TypeOf(v).Elem()) {
		return ErrSetup
	}
	return nil
}
func setupShape(v any, t reflect.Type) bool {
	if t.Kind() == reflect.Pointer {
		if v == nil {
			return true
		}
		return setupShape(v, t.Elem())
	}
	if t == reflect.TypeOf(time.Time{}) {
		_, ok := v.(string)
		return ok
	}
	if v == nil {
		return false
	}
	switch t.Kind() {
	case reflect.Struct:
		obj, ok := v.(map[string]any)
		if !ok {
			return false
		}
		fields := map[string]reflect.StructField{}
		var collect func(reflect.Type)
		collect = func(typ reflect.Type) {
			for i := 0; i < typ.NumField(); i++ {
				f := typ.Field(i)
				if f.Anonymous {
					collect(f.Type)
					continue
				}
				tag := f.Tag.Get("json")
				name := strings.Split(tag, ",")[0]
				if name != "" && name != "-" {
					fields[name] = f
				}
			}
		}
		collect(t)
		for k := range obj {
			if _, ok := fields[k]; !ok {
				return false
			}
		}
		for k, f := range fields {
			x, present := obj[k]
			if !present {
				if strings.Contains(f.Tag.Get("json"), ",omitempty") {
					continue
				}
				return false
			}
			if !setupShape(x, f.Type) {
				return false
			}
		}
		return true
	case reflect.Slice:
		a, ok := v.([]any)
		if !ok {
			return false
		}
		for _, x := range a {
			if !setupShape(x, t.Elem()) {
				return false
			}
		}
		return true
	case reflect.String:
		_, ok := v.(string)
		return ok
	case reflect.Bool:
		_, ok := v.(bool)
		return ok
	case reflect.Int, reflect.Int64, reflect.Uint16:
		_, ok := v.(json.Number)
		return ok
	}
	return false
}

func setupEndpointValid(p ProxyEndpoint) bool {
	if p.Port == 0 {
		p.Port = 1
	}
	return p.Valid()
}
