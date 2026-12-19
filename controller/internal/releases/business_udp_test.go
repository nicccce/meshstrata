package releases

import (
	"encoding/json"
	"strings"
	"testing"
	"time"

	"github.com/nicccce/meshstrata/controller/internal/stage3"
	"github.com/nicccce/meshstrata/controller/internal/storage/dbgen"
	"github.com/nicccce/meshstrata/internal/control"
	"github.com/nicccce/meshstrata/internal/domain"
)

// Exercise the real publication, reservation, receipt and download services
// with simulated authenticated Agent receipts, including a newer TCP draft.
func TestBusinessUDPFromPreparedSocketsToDownload(t *testing.T) {
	j := jointFor(t, 3)
	var ids []domain.ID
	protocols := []domain.Protocol{domain.TUIC, domain.AnyTLS, domain.SS2022}
	for node, report := range j.reports {
		idx := len(ids)
		ids = append(ids, node)
		s := &report.Sockets[0]
		s.Protocol = protocols[idx]
		report.Capabilities[0].Protocol = s.Protocol
		s.Spec.RequestedPort = 0
		if s.Protocol == domain.SS2022 {
			s.Spec.Transport = "tcp_udp"
		} else {
			s.Spec.Certificate = &control.LocalMaterial{ID: idFor(t, "cert"), Purpose: "tls_certificate"}
			s.Spec.PrivateKey = &control.LocalMaterial{ID: idFor(t, "key"), Purpose: "tls_private_key"}
			s.Spec.TLSLeafSHA256 = control.TLSLeafSHA256(strings.Repeat("a", 64))
			if s.Protocol == domain.TUIC {
				s.Spec.Transport = "udp"
			}
		}
		s.Pin = j.pin("socket", s.Spec)
		j.reports[node] = report
	}
	j.refresh()
	d := j.draft("mixed", ids)
	d.BusinessUDP = true
	for i, node := range ids[:2] {
		ep := &d.Hops[i].Endpoint
		ep.Cipher, ep.Protocol, ep.ServerName = "", protocols[i], "server.example"
		ep.TLSLeafSHA256 = j.reports[node].Sockets[0].Spec.TLSLeafSHA256
	}
	route := j.publish(d)
	if !route.Tail.BusinessUDP || route.Verification != domain.NotChecked {
		t.Fatal("a published route has no subscription listener yet")
	}
	profile, issues, err := j.rules.SaveProfile(j.ctx, domain.Mutation{IdempotencyKey: "udp-profile"}, stage3.ProfileInput{
		Name: "policy", Source: "DST-PORT,443,REJECT\nDOMAIN,chat.example,PROXY\nMATCH,PROXY",
	})
	must(t, err)
	if len(issues) > 0 {
		t.Fatal(issues)
	}
	draft := stage3.SubscriptionDraft{Name: "UDP", ExpiresAt: j.now.Add(time.Hour), Routes: []control.Pin{route.Pin}, Profile: profile,
		Preferences: stage3.ClientPreferences{Mode: "tun", BusinessUDP: true, AllRoutesGroup: true, AutoSelect: true,
			DNS: stage3.ClientDNS{Bootstrap: []string{"1.1.1.1"}, ProxyServers: []string{"https://1.1.1.1/dns-query"}, Business: []string{"https://1.0.0.1/dns-query"}}}}
	v, err := j.subs.Create(j.ctx, domain.Mutation{IdempotencyKey: "udp-sub"}, draft)
	must(t, err)
	link, err := j.subs.DownloadLink(j.ctx, v.Entity.ID)
	must(t, err)
	token := link.DownloadURL[strings.LastIndex(link.DownloadURL, "/")+1:]
	if data, err := j.subs.DownloadFull(j.ctx, token); err == nil || data != nil {
		t.Fatal("downloadable before entry verification")
	}
	j.drive(v.Entity.ID)
	j.reopen()
	j.compose()
	full, err := j.subs.DownloadFull(j.ctx, token)
	must(t, err)
	var cfg struct {
		Proxies []struct{ Type, UUID, Password string }
		Groups  []struct {
			DisableUDP bool `json:"disable-udp"`
		} `json:"proxy-groups"`
		Rules []string
	}
	must(t, json.Unmarshal(full, &cfg))
	if len(cfg.Proxies) != 1 || cfg.Proxies[0].Type != "tuic" || cfg.Proxies[0].UUID == "" || cfg.Proxies[0].Password == "" || len(cfg.Groups) != 3 ||
		len(cfg.Rules) != 3 || cfg.Rules[0] != "DST-PORT,443,REJECT" {
		t.Fatal("client projection lost its protocol or routing policy")
	}
	for _, g := range cfg.Groups {
		if g.DisableUDP {
			t.Fatal("automatic group disabled UDP")
		}
	}
	draft.ID = v.Entity.ID
	draft.Preferences.BusinessUDP = false
	updated, err := j.subs.UpdateConfig(j.ctx, domain.Mutation{IdempotencyKey: "disable-udp", ExpectedRevision: v.Entity.Revision}, draft)
	must(t, err)
	if updated.Entries[0].IdentityID != v.Entries[0].IdentityID {
		t.Fatal("switching client preferences rotated the entry")
	}
	off, err := j.subs.DownloadFull(j.ctx, token)
	must(t, err)
	if !strings.Contains(string(off), "SUB-RULE,(NETWORK,udp),meshstrata-udp") {
		t.Fatal("UDP not blocked on retained TUIC entry")
	}
	d.ID, d.BusinessUDP = route.Pin.ID, false
	_, err = j.routes.SaveDraft(j.ctx, domain.Mutation{IdempotencyKey: "tcp-edit", ExpectedRevision: 1}, d)
	must(t, err)
	must(t, j.store.Read(j.ctx, func(q *dbgen.Queries) error {
		items, err := q.I03CListRoutes(j.ctx, dbgen.I03CListRoutesParams{PageSize: 2})
		if err == nil && (len(items) != 1 || items[0].BusinessUdp != 0 || items[0].PublishedBusinessUdp.Int64 != 1) {
			t.Fatal("draft setting shadowed the published revision")
		}
		return err
	}))
}
