package business

import (
	"context"
	"database/sql"
	"encoding/json"
	"errors"
	"io"
	"net/http"
	"net/netip"
	"reflect"
	"slices"
	"time"

	"github.com/nicccce/meshstrata/controller/internal/storage/dbgen"
	"github.com/nicccce/meshstrata/internal/control"
	"github.com/nicccce/meshstrata/internal/domain"
)

type setupPlanInput struct {
	domain.Mutation
	Contract string               `json:"contract"`
	Choices  control.SetupChoices `json:"choices"`
}
type setupApplyInput struct {
	domain.Mutation
	Contract string      `json:"contract"`
	Plan     control.Pin `json:"plan"`
	Report   control.Pin `json:"report"`
}
type SetupCandidate struct {
	DNS      control.DNSInput             `json:"dns"`
	Sockets  []control.PinnedSocketSpecV2 `json:"sockets"`
	Endpoint control.ProxyEndpoint        `json:"endpoint"`
}
type PreparedRealityHop struct {
	NodeID       domain.ID             `json:"node_id"`
	NodeRevision domain.Revision       `json:"node_revision"`
	NodeConfig   control.Pin           `json:"node_config"`
	DNS          control.Pin           `json:"dns"`
	Socket       control.Pin           `json:"socket"`
	Endpoint     control.ProxyEndpoint `json:"endpoint"`
	DialIP       string                `json:"dial_ip"`
}
type SetupPrepared struct {
	AllowedNextNodes []domain.ID        `json:"allowed_next_nodes"`
	Preparation      Preparation        `json:"preparation"`
	Hop              PreparedRealityHop `json:"hop"`
}
type SetupStatus struct {
	Contract     string          `json:"contract"`
	NodeID       domain.ID       `json:"node_id"`
	NodeRevision domain.Revision `json:"node_revision"`
	Plan         *control.Pin    `json:"plan"`
	Report       *control.Pin    `json:"report"`
	State        string          `json:"state"`
	Issue        *setupIssue     `json:"issue,omitempty"`
	ObservedAt   *string         `json:"observed_at"`
	ExpiresAt    *time.Time      `json:"expires_at"`
	Candidate    *SetupCandidate `json:"candidate"`
	Prepared     *SetupPrepared  `json:"prepared"`
}
type setupIssue struct {
	Code string `json:"code"`
}

func decodeSetup(w http.ResponseWriter, r *http.Request, v any) error {
	raw, e := io.ReadAll(http.MaxBytesReader(w, r.Body, 256<<10))
	defer clear(raw)
	if e != nil || r.Header.Get("Content-Type") != "application/json" || r.URL.RawQuery != "" || r.URL.ForceQuery || control.DecodeSetupJSON(raw, v) != nil {
		return problem(domain.InvalidArgument)
	}
	return nil
}
func setupNode(ctx context.Context, q *dbgen.Queries, id domain.ID) (dbgen.Node, error) {
	n, e := q.GetNode(ctx, string(id))
	if e != nil {
		return n, e
	}
	if n.RemovedAt.Valid {
		return n, problem(domain.NotFound)
	}
	if n.ConnectionMode != "direct" {
		return n, problem("SETUP_UNSUPPORTED")
	}
	return n, nil
}
func setupDependencies(ctx context.Context, q *dbgen.Queries, node domain.ID) error {
	count, e := q.I03CActiveListeners(ctx, string(node))
	if e != nil {
		return e
	}
	deps, e := q.I03CNodeDependencies(ctx, string(node))
	if deps == nil {
		deps = []string{}
	}
	if e != nil {
		return e
	}
	if count > 0 || len(deps) > 0 {
		return problem(domain.DependencyInUse)
	}
	return nil
}
func (s *Service) setupPlan(w http.ResponseWriter, r *http.Request) (any, error) {
	var in setupPlanInput
	if e := decodeSetup(w, r, &in); e != nil {
		return nil, e
	}
	if e := mutation(in.Mutation, false); e != nil {
		return nil, e
	}
	if in.Contract != control.SetupContract || !in.Choices.Valid() {
		return nil, problem(domain.InvalidArgument)
	}
	advertise, ae := netip.ParseAddr(in.Choices.AdvertiseHost)
	if ae != nil || !advertise.Is4() {
		return nil, problem("SETUP_UNSUPPORTED")
	}
	node, e := id(r)
	if e != nil {
		return nil, e
	}
	if slices.Contains(in.Choices.AllowedNextNodes, node) {
		return nil, problem(domain.InvalidArgument)
	}
	probe := netip.AddrPortFrom(netip.MustParseAddr(in.Choices.Canary.Host), in.Choices.Canary.Port)
	if !slices.Contains(s.SetupProbes, probe) {
		return nil, problem("LOCAL_POLICY_DENIED")
	}
	digest, _ := control.ComponentDigest(in)
	var out control.SetupPlan
	e = s.DB.Write(r.Context(), func(q *dbgen.Queries) error {
		n, e := setupNode(r.Context(), q, node)
		if e != nil {
			return e
		}
		old, e := q.SetupPlanMutation(r.Context(), dbgen.SetupPlanMutationParams{NodeID: string(node), IdemKey: in.IdempotencyKey})
		if e == nil {
			if old.RequestDigest != digest {
				return problem(domain.IdempotencyConflict)
			}
			return json.Unmarshal(old.Plan, &out)
		}
		if !errors.Is(e, sql.ErrNoRows) {
			return e
		}
		if n.Revision != int64(in.ExpectedRevision) {
			return conflict(domain.Revision(n.Revision))
		}
		if e = setupDependencies(r.Context(), q, node); e != nil {
			return e
		}
		for _, next := range in.Choices.AllowedNextNodes {
			if _, e := setupNode(r.Context(), q, next); e != nil {
				return e
			}
		}
		dnsRevision, e := q.SetupLatestDNSRevision(r.Context(), string(node))
		if e != nil {
			return e
		}
		if n.TargetDnsRevision > dnsRevision {
			dnsRevision = n.TargetDnsRevision
		}
		if dnsRevision >= int64(domain.MaxRevision) {
			return problem("SETUP_UNSUPPORTED")
		}
		key, e := domain.NewID("setup")
		if e != nil {
			return e
		}
		d, _ := control.ComponentDigest(in.Choices)
		out = control.SetupPlan{Contract: control.SetupContract, NodeID: node, NodeRevision: in.ExpectedRevision, Plan: control.Pin{ID: key, Revision: domain.Revision(dnsRevision + 1), Digest: d}, ExpiresAt: s.setupNow().UTC().Add(30 * time.Minute), Choices: in.Choices}
		raw, _ := json.Marshal(out)
		return q.SetupPutPlan(r.Context(), dbgen.SetupPutPlanParams{ID: string(key), NodeID: string(node), NodeRevision: n.Revision, Digest: d, ExpiresAt: out.ExpiresAt.Format(time.RFC3339Nano), Plan: raw, IdemKey: in.IdempotencyKey, RequestDigest: digest})
	})
	return out, e
}
func readSetupPlan(row dbgen.I04SetupPlan) (control.SetupPlan, error) {
	var p control.SetupPlan
	e := control.DecodeSetupJSON(row.Plan, &p)
	if e == nil && !p.Valid() {
		e = control.ErrSetup
	}
	return p, e
}

// RecordSetupReport is called only by the negotiated authenticated control session.
func (s *Service) RecordSetupReport(ctx context.Context, node domain.ID, report control.SetupReport) (control.SetupReceipt, error) {
	receipt := control.SetupReceipt{Contract: control.SetupContract, Plan: report.Plan, Report: report.Report, State: "rejected", Code: "SETUP_REPORT_MISMATCH"}
	if !control.SessionFromContext(ctx).Valid() || s.SetupSession == nil || s.SetupSession(node) != control.SessionFromContext(ctx) || !report.Valid() {
		return receipt, control.ErrSetup
	}
	raw, _ := json.Marshal(report)
	e := s.DB.Write(ctx, func(q *dbgen.Queries) error {
		if s.SetupSession(node) != control.SessionFromContext(ctx) {
			return control.ErrSetup
		}
		n, e := setupNode(ctx, q, node)
		if e != nil {
			return e
		}
		row, e := q.SetupLatestPlan(ctx, string(node))
		if e != nil {
			return e
		}
		p, e := readSetupPlan(row)
		if e != nil {
			return e
		}
		if p.Plan != report.Plan || !p.ExpiresAt.After(s.setupNow()) {
			return problem("SETUP_PLAN_STALE")
		}
		prior, pe := q.SetupReport(ctx, string(p.Plan.ID))
		if pe == nil {
			applied, ae := q.SetupApplied(ctx, string(p.Plan.ID))
			expected := int64(p.NodeRevision)
			if ae == nil {
				expected = applied
			} else if !errors.Is(ae, sql.ErrNoRows) {
				return ae
			}
			if n.Revision != expected {
				return problem("SETUP_PLAN_STALE")
			}
			if prior.ReportID != string(report.Report.ID) || prior.Digest != report.Report.Digest || !reflect.DeepEqual(prior.Report, raw) {
				return problem("SETUP_REPORT_MISMATCH")
			}
			return nil
		}
		if !errors.Is(pe, sql.ErrNoRows) {
			return pe
		}
		if p.NodeRevision != domain.Revision(n.Revision) {
			return problem("SETUP_PLAN_STALE")
		}
		if !report.Matches(p) || report.CreatedAt.Before(p.ExpiresAt.Add(-30*time.Minute)) || report.CreatedAt.After(s.setupNow().Add(30*time.Second)) {
			return problem("SETUP_REPORT_MISMATCH")
		}
		return q.SetupPutReport(ctx, dbgen.SetupPutReportParams{PlanID: string(p.Plan.ID), NodeID: string(node), ReportID: string(report.Report.ID), Digest: report.Report.Digest, Report: raw})
	})
	if e == nil {
		receipt.State = "accepted"
		receipt.Code = ""
		return receipt, nil
	}
	var p *domain.Problem
	if errors.As(e, &p) && p.Code == "SETUP_PLAN_STALE" {
		receipt.Code = "SETUP_PLAN_STALE"
	}
	return receipt, nil
}
func (s *Service) getSetup(_ http.ResponseWriter, r *http.Request) (any, error) {
	node, e := id(r)
	if e != nil {
		return nil, e
	}
	if r.URL.RawQuery != "" || r.URL.ForceQuery {
		return nil, problem(domain.InvalidArgument)
	}
	return s.setupStatus(r.Context(), node)
}
func (s *Service) setupStatus(ctx context.Context, node domain.ID) (SetupStatus, error) {
	out := SetupStatus{Contract: control.SetupContract, NodeID: node, State: "unplanned"}
	e := s.DB.Read(ctx, func(q *dbgen.Queries) error {
		n, e := setupNode(ctx, q, node)
		if e != nil {
			return e
		}
		out.NodeRevision = domain.Revision(n.Revision)
		row, e := q.SetupLatestPlan(ctx, string(node))
		if errors.Is(e, sql.ErrNoRows) {
			return nil
		}
		if e != nil {
			return e
		}
		p, e := readSetupPlan(row)
		if e != nil {
			return e
		}
		out.Plan = &p.Plan
		out.ExpiresAt = &p.ExpiresAt
		out.State = "awaiting_report"
		applied, ae := q.SetupApplied(ctx, string(p.Plan.ID))
		if ae != nil && !errors.Is(ae, sql.ErrNoRows) {
			return ae
		}
		current := p.ExpiresAt.After(s.setupNow()) && p.NodeRevision == out.NodeRevision
		if ae == nil {
			current = applied == n.Revision
			if applied < n.Revision {
				// Every intervening revision must come from the V2 release path.
				// A rename, re-enrollment or other node edit leaves a gap.
				revisions, e := q.SetupPublishedRevisions(ctx, dbgen.SetupPublishedRevisionsParams{
					NodeID: n.ID, AppliedRevision: applied, CurrentRevision: n.Revision,
				})
				if e != nil {
					return e
				}
				current = revisions == n.Revision-applied
			}
		}
		if !current {
			out.State = "stale"
			out.Issue = &setupIssue{Code: "SETUP_PLAN_STALE"}
			return nil
		}
		if s.SetupSupport != nil {
			connected, supported := s.SetupSupport(node)
			if connected && !supported {
				out.State = "failed"
				out.Issue = &setupIssue{Code: "SETUP_UNSUPPORTED"}
				return nil
			}
		}
		rr, e := q.SetupReport(ctx, string(p.Plan.ID))
		if errors.Is(e, sql.ErrNoRows) {
			return nil
		}
		if e != nil {
			return e
		}
		var report control.SetupReport
		if control.DecodeSetupJSON(rr.Report, &report) != nil || !report.Matches(p) {
			return control.ErrSetup
		}
		out.Report = &report.Report
		out.Candidate = &SetupCandidate{DNS: report.ApprovedDNS, Sockets: report.ApprovedSockets, Endpoint: report.EndpointPublic}
		out.State = "reported"
		if ae != nil {
			return nil
		}
		out.State = "observing"
		// Read the desired preparation and current inventory in this same snapshot.
		prep, e := q.I03CPreparation(ctx, string(node))
		if e != nil {
			return e
		}
		var dns control.DNSInput
		var socks []control.PinnedSocketSpecV2
		if json.Unmarshal(prep.Dns, &dns) != nil || json.Unmarshal(prep.Sockets, &socks) != nil {
			return control.ErrSetup
		}
		if prep.Revision != applied || n.TargetDnsRevision != int64(dns.Pin.Revision) || !reflect.DeepEqual(dns, report.ApprovedDNS) || !reflect.DeepEqual(socks, report.ApprovedSockets) {
			out.State = "stale"
			out.Issue = &setupIssue{Code: "SETUP_PLAN_STALE"}
			return nil
		}
		inv, e := q.I03Inventory(ctx, string(node))
		if errors.Is(e, sql.ErrNoRows) {
			return nil
		}
		if e != nil {
			return e
		}
		expires, e := time.Parse(time.RFC3339Nano, inv.ExpiresAt)
		if e != nil {
			return e
		}
		var observedDNS control.DNSInput
		if json.Unmarshal(inv.Dns, &observedDNS) != nil {
			return control.ErrSetup
		}
		if inv.NodeRevision != n.Revision || inv.DnsDigest != dns.Pin.Digest || !expires.After(s.setupNow()) || !reflect.DeepEqual(dns, observedDNS) {
			return nil
		}
		observed, e := q.I03Sockets(ctx, string(node))
		if e != nil {
			return e
		}
		if len(observed) != len(socks) {
			return nil
		}
		for i, os := range observed {
			var spec control.SocketSpec
			if json.Unmarshal(os.Spec, &spec) != nil {
				return control.ErrSetup
			}
			ss := socks[i]
			if safePin(os.ConfigID, os.ConfigRevision, os.ConfigDigest) != ss.Pin || !reflect.DeepEqual(spec, ss.Spec) || os.Protocol != string(ss.Protocol) || os.PoolFirst != int64(ss.PoolFirst) || os.PoolLast != int64(ss.PoolLast) {
				return nil
			}
		}
		// Prove one current local address suitable for the advertised literal/name.
		ifaces, e := q.SetupInterfaces(ctx, string(node))
		if e != nil {
			return e
		}
		addresses := []string{}
		for _, iface := range ifaces {
			if iface.Up != 0 {
				addresses = append(addresses, iface.Address)
			}
		}
		dial := setupDialAddress(p.Choices.ListenAddress, p.Choices.AdvertiseHost, addresses)
		if dial == "" {
			return nil
		}
		out.State = "ready"
		out.ObservedAt = &inv.ObservedAt
		observation := &Observation{Revision: out.NodeRevision, ObservedAt: inv.ObservedAt, ExpiresAt: inv.ExpiresAt, Current: true, Capabilities: []control.ProtocolCapabilityV2{{Available: true, Protocol: domain.VLESS, BusinessUDP: domain.NotChecked}}}
		deps, e := q.I03CNodeDependencies(ctx, string(node))
		if e != nil {
			return e
		}
		if deps == nil {
			deps = []string{}
		}
		out.Prepared = &SetupPrepared{AllowedNextNodes: p.Choices.AllowedNextNodes, Preparation: Preparation{NodeID: node, Revision: out.NodeRevision, PreparedRevision: domain.Revision(applied), DNS: dns, Sockets: socks, Dependencies: deps, Observation: observation}, Hop: PreparedRealityHop{NodeID: node, NodeRevision: out.NodeRevision, NodeConfig: socks[0].Pin, Socket: socks[0].Pin, DNS: dns.Pin, Endpoint: report.EndpointPublic, DialIP: dial}}
		return nil
	})
	return out, e
}
func (s *Service) setupApply(w http.ResponseWriter, r *http.Request) (any, error) {
	var in setupApplyInput
	if e := decodeSetup(w, r, &in); e != nil {
		return nil, e
	}
	if e := mutation(in.Mutation, false); e != nil {
		return nil, e
	}
	if in.Contract != control.SetupContract || !in.Plan.Valid() || !in.Report.Valid() {
		return nil, problem(domain.InvalidArgument)
	}
	node, e := id(r)
	if e != nil {
		return nil, e
	}
	digest, _ := control.ComponentDigest(in)
	op := "setup-apply/" + string(node)
	var result SetupStatus
	e = s.DB.Write(r.Context(), func(q *dbgen.Queries) error {
		n, e := setupNode(r.Context(), q, node)
		if e != nil {
			return e
		}
		old, e := q.I03CMutation(r.Context(), dbgen.I03CMutationParams{Operation: op, IdemKey: in.IdempotencyKey})
		if e == nil {
			if old.Digest != digest {
				return problem(domain.IdempotencyConflict)
			}
			return json.Unmarshal(old.Result, &result)
		}
		if !errors.Is(e, sql.ErrNoRows) {
			return e
		}
		if n.Revision != int64(in.ExpectedRevision) {
			return conflict(domain.Revision(n.Revision))
		}
		row, e := q.SetupLatestPlan(r.Context(), string(node))
		if e != nil {
			return e
		}
		p, e := readSetupPlan(row)
		if e != nil {
			return e
		}
		if in.Plan != p.Plan || p.NodeRevision != in.ExpectedRevision || !p.ExpiresAt.After(s.setupNow()) {
			return problem("SETUP_PLAN_STALE")
		}
		rr, e := q.SetupReport(r.Context(), string(p.Plan.ID))
		if e != nil {
			return problem("SETUP_REPORT_MISMATCH")
		}
		var report control.SetupReport
		if control.DecodeSetupJSON(rr.Report, &report) != nil || report.Report != in.Report || !report.Matches(p) {
			return problem("SETUP_REPORT_MISMATCH")
		}
		if e = setupDependencies(r.Context(), q, node); e != nil {
			return e
		}
		if e = validatePreparation(in.ExpectedRevision, report.ApprovedDNS, report.ApprovedSockets); e != nil {
			return e
		}
		dns, _ := json.Marshal(report.ApprovedDNS)
		socks, _ := json.Marshal(report.ApprovedSockets)
		if e = savePreparation(r.Context(), q, node, in.ExpectedRevision, report.ApprovedDNS, report.ApprovedSockets, digest, dns, socks); e != nil {
			return e
		}
		if e = q.SetupPutApplied(r.Context(), dbgen.SetupPutAppliedParams{PlanID: string(p.Plan.ID), NodeRevision: n.Revision + 1}); e != nil {
			return e
		}
		result = SetupStatus{Contract: control.SetupContract, NodeID: node, NodeRevision: in.ExpectedRevision + 1, Plan: &p.Plan, Report: &report.Report, State: "observing", ExpiresAt: &p.ExpiresAt, Candidate: &SetupCandidate{DNS: report.ApprovedDNS, Sockets: report.ApprovedSockets, Endpoint: report.EndpointPublic}}
		raw, _ := json.Marshal(result)
		return q.I03CPutMutation(r.Context(), dbgen.I03CPutMutationParams{Operation: op, IdemKey: in.IdempotencyKey, Digest: digest, Result: raw})
	})
	return result, e
}

func (s *Service) setupNow() time.Time {
	if s.SetupNow != nil {
		return s.SetupNow()
	}
	return time.Now()
}

// Listener inventory proves the local binding. DialIP remains the explicitly
// approved numeric advertised endpoint, including a reviewed NAT public address.
// Material readiness does not claim public reachability; publication verifies it.
func setupDialAddress(listenAddress, advertiseHost string, addresses []string) string {
	listen, le := netip.ParseAddr(listenAddress)
	advertise, ae := netip.ParseAddr(advertiseHost)
	if le != nil || ae != nil || !listen.Is4() || !advertise.Is4() || advertise.IsUnspecified() || advertise.IsMulticast() {
		return ""
	}
	for _, value := range addresses {
		ip, e := netip.ParseAddr(value)
		if e == nil && ip.Is4() && !ip.IsUnspecified() && (listen.IsUnspecified() || listen == ip) {
			return advertise.String()
		}
	}
	return ""
}
