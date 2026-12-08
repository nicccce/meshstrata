package mihomo

import (
	"strings"
	"testing"
)

func TestUsageCounterDecodingPrivacyAndUnknown(t *testing.T) {
	raw := `{"connections":[{"id":"11111111-1111-1111-1111-111111111111","metadata":{"inboundName":"listener_11111111111111111111111111111111","host":"PRIVATE","inboundUser":"SECRET"},"upload":9007199254740993,"download":7}]}`
	rows, err := decodeUsageConnections([]byte(raw))
	if err != nil || len(rows) != 1 || rows[0].Stats.Uploaded != "9007199254740993" || rows[0].Stats.Total != "9007199254741000" {
		t.Fatal(rows, err)
	}
	for _, bad := range []string{`{}`, strings.Replace(raw, `"upload":9007199254740993`, `"upload":null`, 1), strings.Replace(raw, `"upload":9007199254740993`, `"upload":-1`, 1), strings.Replace(raw, `"upload":9007199254740993`, `"upload":18446744073709551615`, 1), strings.Replace(raw, `"download":7`, `"download":7,"download":8`, 1), strings.Replace(raw, `"inboundName":"listener_11111111111111111111111111111111"`, `"inboundName":""`, 1)} {
		if _, err := decodeUsageConnections([]byte(bad)); err == nil {
			t.Fatal("bad snapshot", bad)
		}
	}
	rows, err = decodeUsageConnections([]byte(`{"connections":[]}`))
	if err != nil || len(rows) != 0 {
		t.Fatal("trusted empty", err)
	}
}
