package enrollment

import (
	"context"
	"database/sql"
	"encoding/json"
	"errors"
	"io"
	"net"
	"net/http"
	"net/netip"
	"strings"
	"time"

	"github.com/nicccce/meshstrata/controller/internal/storage/dbgen"
	"github.com/nicccce/meshstrata/internal/domain"
	"github.com/nicccce/meshstrata/internal/secretstore"
)

const locationTTL = 24 * time.Hour

// Only the composition/test boundary may supply a transport. No configurable
// provider URL, arbitrary host, DNS resolution of node names, or browser token.
type LocationSettings struct {
	Revision   domain.Revision `json:"revision"`
	Enabled    bool            `json:"enabled"`
	Configured bool            `json:"configured"`
	Provider   string          `json:"provider"`
	UpdatedAt  string          `json:"updated_at"`
}
type LocationSettingsInput struct {
	ExpectedRevision domain.Revision `json:"expected_revision"`
	Enabled          *bool           `json:"enabled"`
	Token            *string         `json:"token,omitempty"`
}

func locationSettingsDTO(v dbgen.B13LocationSetting) LocationSettings {
	return LocationSettings{domain.Revision(v.Revision), v.Enabled != 0, v.CredentialRef.Valid, "ipinfo_core", v.UpdatedAt}
}
func (s *Service) LocationSettings(ctx context.Context) (out LocationSettings, err error) {
	err = s.repo.db.Read(ctx, func(q *dbgen.Queries) error {
		v, e := q.B13LocationSettings(ctx)
		out = locationSettingsDTO(v)
		return e
	})
	return
}
func (s *Service) SaveLocationSettings(ctx context.Context, in LocationSettingsInput) (out LocationSettings, err error) {
	if !in.ExpectedRevision.Valid() || in.Enabled == nil {
		return out, problem(domain.InvalidArgument)
	}
	var ref domain.ID
	var sealed secretstore.Sealed
	if in.Token != nil {
		// Tokens are opaque ASCII without whitespace; no response/log ever includes them.
		if len(*in.Token) < 1 || len(*in.Token) > 512 || strings.IndexFunc(*in.Token, func(r rune) bool { return r <= 32 || r >= 127 }) >= 0 {
			return out, problem(domain.InvalidArgument)
		}
		ref, err = domain.NewID("cred")
		if err != nil {
			return
		}
		raw := []byte(*in.Token)
		defer clear(raw)
		sealed, err = s.cipher.Seal(ctx, secretstore.Binding{Ref: ref, Purpose: secretstore.LocationAPI}, raw)
		if err != nil {
			return
		}
	}
	now := stamp(s.options.Now())
	err = s.repo.db.Write(ctx, func(q *dbgen.Queries) error {
		v, e := q.B13LocationSettings(ctx)
		if e != nil {
			return e
		}
		if int64(in.ExpectedRevision) != v.Revision {
			return conflict(v.Revision)
		}
		next := v.CredentialRef
		if ref != "" {
			if e = q.B01InsertCredential(ctx, dbgen.B01InsertCredentialParams{ID: string(ref), Purpose: string(secretstore.LocationAPI), KeyID: sealed.KeyID, Ciphertext: sealed.Ciphertext, CreatedAt: now}); e != nil {
				return e
			}
			next = sql.NullString{String: string(ref), Valid: true}
		}
		if *in.Enabled && !next.Valid {
			return problem(domain.InvalidArgument)
		}
		enabled := int64(0)
		if *in.Enabled {
			enabled = 1
		}
		n, e := q.B13SaveLocationSettings(ctx, dbgen.B13SaveLocationSettingsParams{Enabled: enabled, CredentialRef: next, UpdatedAt: now, Revision: v.Revision})
		if e != nil {
			return e
		}
		if n != 1 {
			return conflict(v.Revision)
		}
		if ref != "" && v.CredentialRef.Valid {
			if _, e = q.B01RevokeCredential(ctx, dbgen.B01RevokeCredentialParams{ID: v.CredentialRef.String, Purpose: string(secretstore.LocationAPI), RevokedAt: sql.NullString{String: now, Valid: true}}); e != nil {
				return e
			}
		}
		v, e = q.B13LocationSettings(ctx)
		out = locationSettingsDTO(v)
		return e
	})
	s.wakeLocation()
	return
}

// Conservative global-unicast allowlist: IANA special-use, documentation,
// multicast, translated/transition IPv6 and non-IP node addresses never leave.
var excludedLocationPrefixes = func() []netip.Prefix {
	raw := []string{"0.0.0.0/8", "10.0.0.0/8", "100.64.0.0/10", "127.0.0.0/8", "169.254.0.0/16", "172.16.0.0/12", "192.0.0.0/24", "192.0.2.0/24", "192.88.99.0/24", "192.168.0.0/16", "198.18.0.0/15", "198.51.100.0/24", "203.0.113.0/24", "224.0.0.0/4", "240.0.0.0/4", "2001::/23", "2001:db8::/32", "2002::/16", "3fff::/20"}
	out := []netip.Prefix{}
	for _, v := range raw {
		out = append(out, netip.MustParsePrefix(v))
	}
	return out
}()

func publicLocationIP(raw string) string {
	a, e := netip.ParseAddr(raw)
	if e != nil || a.Zone() != "" {
		return ""
	}
	a = a.Unmap()
	if !a.IsGlobalUnicast() {
		return ""
	}
	if a.Is6() && !netip.MustParsePrefix("2000::/3").Contains(a) {
		return ""
	}
	for _, p := range excludedLocationPrefixes {
		if p.Contains(a) {
			return ""
		}
	}
	return a.String()
}
func locationIP(n dbgen.Node) (string, string) {
	// A numeric configured control address is explicitly approved by node creation.
	// Otherwise use the authenticated socket's source IP. Never infer proxy egress.
	raw := n.ControlAddress
	if h, _, e := net.SplitHostPort(raw); e == nil {
		raw = h
	}
	raw = strings.Trim(raw, "[]")
	if ip := publicLocationIP(raw); ip != "" {
		return ip, "control_address"
	}
	if ip := publicLocationIP(n.ObservedSourceIp.String); ip != "" {
		return ip, "observed_source_ip"
	}
	return "", "none"
}

type NodeLocation struct {
	NodeID        domain.ID    `json:"node_id"`
	IP            string       `json:"ip"`
	AddressSource string       `json:"address_source"`
	Source        string       `json:"source"`
	State         string       `json:"state"`
	ErrorCode     string       `json:"error_code"`
	CheckedAt     string       `json:"checked_at"`
	ExpiresAt     string       `json:"expires_at"`
	Metadata      NodeMetadata `json:"metadata"`
}

func locationSnapshot(ctx context.Context, q *dbgen.Queries, id domain.ID, now time.Time) (out NodeLocation, err error) {
	m, e := metadataSnapshot(ctx, q, id, now)
	if e != nil {
		return out, e
	}
	n, e := q.GetNode(ctx, string(id))
	if e != nil {
		return out, e
	}
	ip, src := locationIP(n)
	out = NodeLocation{NodeID: id, IP: ip, AddressSource: src, Source: "none", State: "not_checked", Metadata: m}
	v, e := q.B13Location(ctx, string(id))
	if e != nil && !errors.Is(e, sql.ErrNoRows) {
		return out, e
	}
	cfg, e2 := q.B13LocationSettings(ctx)
	if e2 != nil {
		return out, e2
	}
	if e == nil {
		out.State = v.State
		out.ErrorCode = v.ErrorCode
		out.CheckedAt = v.FinishedAt
		out.ExpiresAt = v.ExpiresAt
		if v.Ip != ip || v.SettingsRevision != cfg.Revision {
			out.State = "stale"
			out.ErrorCode = ""
		}
		if out.State == "located" {
			out.Source = "ipinfo"
			t, _ := time.Parse(time.RFC3339Nano, v.ExpiresAt)
			if !now.Before(t) {
				out.State = "stale"
			}
		}
	}
	if m.ManualLocation {
		out.Source = "manual"
		out.State = "manual"
		out.ErrorCode = ""
	} else if ip == "" {
		out.State = "no_public_ip"
		out.Source = "none"
	} else if cfg.Enabled == 0 {
		out.State = "disabled"
	}
	// Old automatic display values are never presented as belonging to a new IP.
	if out.Source != "manual" && out.State != "located" {
		out.Metadata.Country = ""
		out.Metadata.City = ""
	}
	return out, nil
}
func (s *Service) Location(ctx context.Context, id domain.ID) (out NodeLocation, err error) {
	if !id.Valid() {
		return out, problem(domain.InvalidArgument)
	}
	err = s.repo.db.Read(ctx, func(q *dbgen.Queries) error {
		var e error
		out, e = locationSnapshot(ctx, q, id, s.options.Now())
		return e
	})
	return
}

type LocationRequest struct {
	domain.Mutation
	IP string `json:"ip"`
}

func (s *Service) RequestLocation(ctx context.Context, id domain.ID, in LocationRequest) (out NodeLocation, err error) {
	if !id.Valid() || !in.ExpectedRevision.Valid() || !validKey(in.IdempotencyKey) {
		return out, problem(domain.InvalidArgument)
	}
	err = s.repo.db.Write(ctx, func(q *dbgen.Queries) error {
		v, e := locationSnapshot(ctx, q, id, s.options.Now())
		if e != nil {
			return e
		}
		old, e := q.B02GetMutation(ctx, dbgen.B02GetMutationParams{Scope: "location:" + string(id), IdempotencyKey: in.IdempotencyKey})
		if e == nil {
			if old.RequestDigest != requestHash(in) {
				return problem(domain.IdempotencyConflict)
			}
			out = v
			return nil
		}
		if !errors.Is(e, sql.ErrNoRows) {
			return e
		}
		if v.Metadata.Revision != in.ExpectedRevision {
			return conflict(int64(v.Metadata.Revision))
		}
		if v.IP != in.IP {
			return problem(domain.RevisionConflict)
		}
		if e = q.B02InsertMutation(ctx, dbgen.B02InsertMutationParams{Scope: "location:" + string(id), IdempotencyKey: in.IdempotencyKey, RequestDigest: requestHash(in), NodeID: string(id), Revision: int64(v.Metadata.Revision)}); e != nil {
			return e
		}
		if v.State == "manual" || v.State == "no_public_ip" || v.State == "disabled" {
			out = v
			return nil
		}
		cfg, e := q.B13LocationSettings(ctx)
		if e != nil {
			return e
		}
		// Repeated requests coalesce. Provider calls are bounded and cache-aware.
		if v.State != "queued" && v.State != "pending" {
			e = q.B13SaveLocation(ctx, dbgen.B13SaveLocationParams{NodeID: string(id), Ip: v.IP, MetadataRevision: int64(v.Metadata.Revision), SettingsRevision: cfg.Revision, State: "queued", RequestedAt: stamp(s.options.Now())})
			if e != nil {
				return e
			}
		}
		out, e = locationSnapshot(ctx, q, id, s.options.Now())
		return e
	})
	s.wakeLocation()
	return
}
func (s *Service) wakeLocation() {
	select {
	case s.locationWake <- struct{}{}:
	default:
	}
}
func (s *Service) observeSource(ctx context.Context, id domain.ID, remote string) {
	host, _, e := net.SplitHostPort(remote)
	if e != nil {
		return
	}
	a, e := netip.ParseAddr(host)
	if e != nil {
		return
	}
	_ = s.repo.db.Write(ctx, func(q *dbgen.Queries) error {
		return q.B13ObserveSource(ctx, dbgen.B13ObserveSourceParams{ID: string(id), ObservedSourceIp: sql.NullString{String: a.Unmap().String(), Valid: true}})
	})
	s.wakeLocation()
}

// RunLocations is owned and awaited by the Controller lifetime. Restart recovers
// queued/pending work; periodic scanning detects authenticated address changes.
func (s *Service) RunLocations(ctx context.Context) error {
	ticker := time.NewTicker(5 * time.Second)
	defer ticker.Stop()
	for {
		if ctx.Err() != nil {
			return ctx.Err()
		}
		s.reconcileLocations(ctx)
		select {
		case <-ctx.Done():
			return ctx.Err()
		case <-ticker.C:
		case <-s.locationWake:
		}
	}
}
func (s *Service) reconcileLocations(ctx context.Context) {
	if !s.locationMu.TryLock() {
		return
	}
	defer s.locationMu.Unlock()
	cursor := ""
	for ctx.Err() == nil {
		var nodes []dbgen.Node
		e := s.repo.db.Read(ctx, func(q *dbgen.Queries) error {
			var e error
			nodes, e = q.ListNodes(ctx, dbgen.ListNodesParams{ID: cursor, Limit: 50})
			return e
		})
		if e != nil || len(nodes) == 0 {
			return
		}
		for _, n := range nodes {
			if ctx.Err() != nil {
				return
			}
			if !n.RemovedAt.Valid {
				s.processLocation(ctx, domain.ID(n.ID))
			}
		}
		cursor = nodes[len(nodes)-1].ID
		if len(nodes) < 50 {
			return
		}
	}
}
func (s *Service) processLocation(ctx context.Context, id domain.ID) {
	var job dbgen.B13SaveLocationParams
	var credential dbgen.Credential
	var cached dbgen.B13LocationCache
	e := s.repo.db.Write(ctx, func(q *dbgen.Queries) error {
		v, e := locationSnapshot(ctx, q, id, s.options.Now())
		if e != nil {
			return e
		}
		if v.State == "manual" || v.State == "no_public_ip" || v.State == "disabled" || v.State == "located" {
			return nil
		}
		cfg, e := q.B13LocationSettings(ctx)
		if e != nil {
			return e
		}
		old, e := q.B13Location(ctx, string(id))
		if e != nil && !errors.Is(e, sql.ErrNoRows) {
			return e
		}
		if e == nil && v.State == "failed" {
			t, _ := time.Parse(time.RFC3339Nano, old.FinishedAt)
			if s.options.Now().Before(t.Add(10 * time.Minute)) {
				return nil
			}
		}
		credential, e = q.B01GetCredential(ctx, dbgen.B01GetCredentialParams{ID: cfg.CredentialRef.String, Purpose: string(secretstore.LocationAPI)})
		if e != nil {
			return e
		}
		job = dbgen.B13SaveLocationParams{NodeID: string(id), Ip: v.IP, MetadataRevision: int64(v.Metadata.Revision), SettingsRevision: cfg.Revision, State: "pending", RequestedAt: stamp(s.options.Now())}
		cached, e = q.B13LocationCache(ctx, v.IP)
		if e != nil && !errors.Is(e, sql.ErrNoRows) {
			return e
		}
		return q.B13SaveLocation(ctx, job)
	})
	if e != nil || job.NodeID == "" {
		return
	}
	country, city, expires := cached.Country, cached.City, cached.ExpiresAt
	expiry, _ := time.Parse(time.RFC3339Nano, expires)
	code := ""
	if !s.options.Now().Before(expiry) {
		raw, err := s.cipher.Open(ctx, secretstore.Binding{Ref: domain.ID(credential.ID), Purpose: secretstore.LocationAPI}, secretstore.Sealed{KeyID: credential.KeyID, Ciphertext: credential.Ciphertext})
		if err != nil {
			code = "CREDENTIAL_UNAVAILABLE"
		} else {
			country, city, code = s.lookupLocation(ctx, job.Ip, raw)
			clear(raw)
		}
		expires = stamp(s.options.Now().Add(locationTTL))
	}
	if ctx.Err() != nil {
		return
	}
	_ = s.repo.db.Write(ctx, func(q *dbgen.Queries) error {
		v, e := locationSnapshot(ctx, q, id, s.options.Now())
		if e != nil {
			return e
		}
		cfg, e := q.B13LocationSettings(ctx)
		if e != nil {
			return e
		}
		old, e := q.B13Location(ctx, string(id))
		if e != nil {
			return e
		}
		// Fence both the selected address and every concurrent manual/config write.
		if old.RequestedAt != job.RequestedAt || old.Ip != job.Ip {
			return nil
		}
		job.FinishedAt = stamp(s.options.Now())
		job.ExpiresAt = expires
		job.State = "failed"
		job.ErrorCode = code
		if v.Metadata.ManualLocation || int64(v.Metadata.Revision) != job.MetadataRevision || v.IP != job.Ip || cfg.Revision != job.SettingsRevision {
			job.State = "stale"
			job.ErrorCode = ""
			return q.B13SaveLocation(ctx, job)
		}
		if code == "" {
			if e = q.B13SaveLocationCache(ctx, dbgen.B13SaveLocationCacheParams{Ip: job.Ip, Country: country, City: city, FetchedAt: job.FinishedAt, ExpiresAt: expires}); e != nil {
				return e
			}
			if e = q.B13InitMetadata(ctx, dbgen.B13InitMetadataParams{NodeID: string(id), UpdatedAt: job.FinishedAt}); e != nil {
				return e
			}
			changed, e := q.B13UpdateMetadata(ctx, dbgen.B13UpdateMetadataParams{NodeID: string(id), Revision: job.MetadataRevision, Regulation: v.Metadata.Regulation, UpdatedAt: job.FinishedAt})
			if e != nil {
				return e
			}
			if changed != 1 {
				return conflict(job.MetadataRevision)
			}
			if _, e = q.B13SetAutoLocation(ctx, dbgen.B13SetAutoLocationParams{ID: string(id), Country: sql.NullString{String: country, Valid: true}, City: sql.NullString{String: city, Valid: city != ""}}); e != nil {
				return e
			}
			job.MetadataRevision++
			job.State = "located"
		}
		return q.B13SaveLocation(ctx, job)
	})
}
func (s *Service) lookupLocation(parent context.Context, ip string, token []byte) (country, city, code string) {
	if publicLocationIP(ip) != ip {
		return "", "", "NO_PUBLIC_IP"
	}
	ctx, cancel := context.WithTimeout(parent, 8*time.Second)
	defer cancel()
	req, e := http.NewRequestWithContext(ctx, "GET", "https://api.ipinfo.io/lookup/"+ip, nil)
	if e != nil {
		return "", "", "PROVIDER_UNAVAILABLE"
	}
	req.Header.Set("Authorization", "Bearer "+string(token))
	req.Header.Set("Accept", "application/json")
	transport := s.options.LocationTransport
	if transport == nil {
		transport = http.DefaultTransport
	}
	client := &http.Client{Transport: transport, Timeout: 8 * time.Second, CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}
	res, e := client.Do(req)
	if e != nil {
		return "", "", "PROVIDER_UNAVAILABLE"
	}
	defer res.Body.Close()
	switch res.StatusCode {
	case 200:
	case 401, 403:
		return "", "", "PROVIDER_AUTH"
	case 429:
		return "", "", "PROVIDER_RATE_LIMIT"
	default:
		return "", "", "PROVIDER_UNAVAILABLE"
	}
	raw, e := io.ReadAll(io.LimitReader(res.Body, 65537))
	if e != nil || len(raw) > 65536 {
		return "", "", "PROVIDER_RESPONSE"
	}
	var v struct {
		IP  string `json:"ip"`
		Geo *struct {
			Country string  `json:"country"`
			City    *string `json:"city"`
		} `json:"geo"`
	}
	if json.Unmarshal(raw, &v) != nil || publicLocationIP(v.IP) != ip || v.Geo == nil || strings.TrimSpace(v.Geo.Country) == "" || v.Geo.City == nil || !metadataText(v.Geo.Country, 80) || !metadataText(*v.Geo.City, 80) {
		return "", "", "PROVIDER_RESPONSE"
	}
	return strings.TrimSpace(v.Geo.Country), strings.TrimSpace(*v.Geo.City), ""
}
