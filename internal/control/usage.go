package control

// Usage is an explicitly negotiated, one-shot active-connection snapshot.
// Neither connection records nor a historical usage ledger cross this boundary.
import (
	"bytes"
	"encoding/json"
	"errors"
	"io"
	"strconv"
	"strings"
	"time"

	"github.com/nicccce/meshstrata/internal/domain"
)

const UsageSuffix = ".usage-v1"
const UsageMaxEntries = 64
const UsageContract = "meshstrata.subscription.usage.v1"

func UsageBase(offer string) (base string, resources, logs, usage bool) {
	without, usage := strings.CutSuffix(offer, UsageSuffix)
	base, resources, logs = LogTailBase(without)
	if usage && !resources {
		return offer, false, false, false
	}
	return base, resources, logs, usage
}

type UsageIdentity struct {
	EntryID    domain.ID       `json:"entry_id"`
	IdentityID domain.ID       `json:"identity_id"`
	Generation domain.Revision `json:"generation"`
}

func (v UsageIdentity) Valid() bool {
	return v.EntryID.Valid() && v.IdentityID.Valid() && v.Generation.Valid()
}

type UsageStats struct {
	Connections string `json:"active_connections"`
	Uploaded    string `json:"active_uploaded_bytes"`
	Downloaded  string `json:"active_downloaded_bytes"`
	Total       string `json:"active_total_bytes"`
}

func UsageZero() UsageStats { return UsageStats{"0", "0", "0", "0"} }
func UsageSum(a, b UsageStats) (UsageStats, bool) {
	if !a.Valid() || !b.Valid() {
		return UsageStats{}, false
	}
	vals := [4]string{}
	aa := []string{a.Connections, a.Uploaded, a.Downloaded, a.Total}
	bb := []string{b.Connections, b.Uploaded, b.Downloaded, b.Total}
	for i := range aa {
		x, _ := strconv.ParseUint(aa[i], 10, 64)
		y, _ := strconv.ParseUint(bb[i], 10, 64)
		if ^uint64(0)-x < y {
			return UsageStats{}, false
		}
		vals[i] = strconv.FormatUint(x+y, 10)
	}
	return UsageStats{vals[0], vals[1], vals[2], vals[3]}, true
}
func (v UsageStats) Valid() bool {
	for _, x := range []string{v.Connections, v.Uploaded, v.Downloaded, v.Total} {
		if !decimal(&x) {
			return false
		}
	}
	up, _ := strconv.ParseUint(v.Uploaded, 10, 64)
	down, _ := strconv.ParseUint(v.Downloaded, 10, 64)
	total, _ := strconv.ParseUint(v.Total, 10, 64)
	return ^uint64(0)-up >= down && up+down == total
}

type UsageEntry struct {
	UsageIdentity
	State  string      `json:"state"`
	Reason string      `json:"reason,omitempty"`
	Stats  *UsageStats `json:"stats"`
}

func UsageReason(v string) bool {
	switch v {
	case "offline", "unsupported", "busy", "timed_out", "binding_unverified", "runtime_unavailable", "snapshot_unavailable", "unattributed_connections", "entry_inactive", "subscription_inactive", "capacity", "counter_overflow":
		return true
	}
	return false
}

type UsageSnapshot struct {
	StartedAt  time.Time    `json:"started_at"`
	FinishedAt time.Time    `json:"finished_at"`
	Entries    []UsageEntry `json:"entries"`
}
type UsageRequest struct {
	ID       domain.ID       `json:"id"`
	Deadline time.Time       `json:"deadline"`
	Entries  []UsageIdentity `json:"entries"`
}

func (v UsageRequest) Valid() bool {
	if !v.ID.Valid() || v.Deadline.IsZero() || len(v.Entries) < 1 || len(v.Entries) > UsageMaxEntries {
		return false
	}
	seen := map[domain.ID]bool{}
	for _, e := range v.Entries {
		if !e.Valid() || seen[e.EntryID] {
			return false
		}
		seen[e.EntryID] = true
	}
	return true
}
func (v UsageSnapshot) Matches(q UsageRequest) bool {
	if v.StartedAt.IsZero() || v.FinishedAt.Before(v.StartedAt) || v.FinishedAt.Sub(v.StartedAt) > 10*time.Second || len(v.Entries) != len(q.Entries) {
		return false
	}
	for i, e := range v.Entries {
		if e.UsageIdentity != q.Entries[i] {
			return false
		}
		if e.State == "available" {
			if e.Reason != "" || e.Stats == nil || !e.Stats.Valid() {
				return false
			}
		} else if e.State != "unavailable" || !UsageReason(e.Reason) || e.Stats != nil {
			return false
		}
	}
	return true
}

type UsageMessage struct {
	Type      string         `json:"type"`
	NodeID    domain.ID      `json:"node_id"`
	SessionID domain.ID      `json:"session_id"`
	RequestID domain.ID      `json:"request_id"`
	Request   *UsageRequest  `json:"request,omitempty"`
	Snapshot  *UsageSnapshot `json:"snapshot,omitempty"`
	ErrorCode string         `json:"error_code,omitempty"`
}

var ErrUsageMessage = errors.New("invalid usage message")

func DecodeUsage(data []byte, node, session domain.ID) (UsageMessage, error) {
	var m UsageMessage
	if len(data) > MaxMessageBytes || !UniqueJSON(data) {
		return m, ErrUsageMessage
	}
	d := json.NewDecoder(bytes.NewReader(data))
	d.DisallowUnknownFields()
	if d.Decode(&m) != nil || d.Decode(new(any)) != io.EOF || !node.Valid() || m.NodeID != node || !session.Valid() || m.SessionID != session || !m.RequestID.Valid() {
		return m, ErrUsageMessage
	}
	switch m.Type {
	case "usage_query":
		if m.Request == nil || !m.Request.Valid() || m.Request.ID != m.RequestID || m.Snapshot != nil || m.ErrorCode != "" {
			return m, ErrUsageMessage
		}
	case "usage_cancel":
		if m.Request != nil || m.Snapshot != nil || m.ErrorCode != "" {
			return m, ErrUsageMessage
		}
	case "usage_result":
		if m.Request != nil || (m.Snapshot == nil) == (m.ErrorCode == "") {
			return m, ErrUsageMessage
		}
		if m.ErrorCode != "" && m.ErrorCode != "busy" && m.ErrorCode != "timed_out" && m.ErrorCode != "runtime_unavailable" {
			return m, ErrUsageMessage
		}
	default:
		return m, ErrUsageMessage
	}
	return m, nil
}
