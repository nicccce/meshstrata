package control

import (
	"encoding/json"
	"github.com/nicccce/meshstrata/internal/domain"
	"strings"
	"testing"
	"time"
)

func usageID(k string) domain.ID { return domain.ID(k + "_11111111111111111111111111111111") }
func TestUsageStrictScopeCountersAndNegotiation(t *testing.T) {
	max := "18446744073709551615"
	a := UsageStats{Connections: "1", Uploaded: max, Downloaded: "0", Total: max}
	if !a.Valid() {
		t.Fatal("uint64 precision lost")
	}
	if _, ok := UsageSum(a, UsageStats{"1", "1", "0", "1"}); ok {
		t.Fatal("overflow accepted")
	}
	for _, n := range []string{"01", "-1", "1.1", "18446744073709551616"} {
		bad := a
		bad.Uploaded = n
		if bad.Valid() {
			t.Fatal(n)
		}
	}
	q := UsageRequest{ID: usageID("q"), Deadline: time.Now().Add(time.Second), Entries: []UsageIdentity{{usageID("entry"), usageID("identity"), 1}}}
	m := UsageMessage{Type: "usage_query", NodeID: usageID("node"), SessionID: usageID("session"), RequestID: q.ID, Request: &q}
	raw, _ := json.Marshal(m)
	if _, err := DecodeUsage(raw, m.NodeID, m.SessionID); err != nil {
		t.Fatal(err)
	}
	for _, bad := range [][]byte{[]byte(strings.Replace(string(raw), `"type":"usage_query"`, `"type":"usage_query","path":"/tmp/other"`, 1)), []byte(strings.Replace(string(raw), `"type":"usage_query"`, `"type":"usage_query","type":"usage_cancel"`, 1))} {
		if _, err := DecodeUsage(bad, m.NodeID, m.SessionID); err == nil {
			t.Fatal("unknown/duplicate field")
		}
	}
	if _, err := DecodeUsage(raw, usageID("other"), m.SessionID); err == nil {
		t.Fatal("cross node")
	}
	snapshot := UsageSnapshot{StartedAt: time.Now(), FinishedAt: time.Now(), Entries: []UsageEntry{{UsageIdentity: q.Entries[0], State: "available", Stats: &a}}}
	if !snapshot.Matches(q) {
		t.Fatal("valid snapshot")
	}
	snapshot.Entries[0].Generation = 2
	if snapshot.Matches(q) {
		t.Fatal("wrong generation")
	}
	for _, base := range []string{"meshstrata.control.v1", SubprotocolV2, SubprotocolV2Setup} {
		b, r, l, u := UsageBase(base + ResourceSuffix + LogTailSuffix + UsageSuffix)
		if b != base || !r || !l || !u {
			t.Fatal("capability", b, r, l, u)
		}
	}
	if _, _, _, u := UsageBase(SubprotocolV2 + UsageSuffix); u {
		t.Fatal("no session negotiation")
	}
}
