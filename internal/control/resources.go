package control

// Resource frames are an opt-in extension, never a legacy query_status command.
import (
	"bytes"
	"encoding/json"
	"errors"
	"io"
	"math"
	"strconv"
	"strings"
	"time"
	"unicode"
	"unicode/utf8"

	"github.com/nicccce/meshstrata/internal/domain"
)

const ResourceSuffix = ".resources-v1"
const ResourceContract = "meshstrata.resources.v1"
const ResourceMaxInterfaces = 128

func ResourceBase(value string) (string, bool) {
	base := strings.TrimSuffix(value, ResourceSuffix)
	switch base {
	case "meshstrata.control.v1", SubprotocolV2, SubprotocolV2ObservationStatus, SubprotocolV2Setup:
		return base, base != value
	}
	return value, false
}

type ResourceStatus struct {
	State  string `json:"state"`
	Reason string `json:"reason,omitempty"`
}
type ResourceInterval struct {
	StartedAt time.Time `json:"started_at"`
	EndedAt   time.Time `json:"ended_at"`
	ElapsedMS float64   `json:"elapsed_ms"`
}
type ResourceScope struct {
	CPU     string `json:"cpu"`
	Memory  string `json:"memory"`
	Disk    string `json:"disk"`
	Network string `json:"network"`
}
type ResourceCPU struct {
	ResourceStatus
	UsagePercent *float64 `json:"usage_percent"`
	LogicalCPUs  *int     `json:"logical_cpus"`
}
type ResourceCapacity struct {
	ResourceStatus
	MeasuredAt     time.Time `json:"measured_at"`
	TotalBytes     *string   `json:"total_bytes"`
	AvailableBytes *string   `json:"available_bytes"`
	UsedBytes      *string   `json:"used_bytes"`
	UsedPercent    *float64  `json:"used_percent"`
}
type ResourceInterface struct {
	ResourceStatus
	Name             string   `json:"name"`
	Index            int      `json:"index"`
	RXBytesPerSecond *float64 `json:"rx_bytes_per_second"`
	TXBytesPerSecond *float64 `json:"tx_bytes_per_second"`
}
type ResourceNetwork struct {
	ResourceStatus
	Interfaces []ResourceInterface `json:"interfaces"`
}
type ResourceSnapshot struct {
	ResourceStatus
	Contract   string           `json:"contract"`
	StartedAt  time.Time        `json:"started_at"`
	FinishedAt time.Time        `json:"finished_at"`
	Interval   ResourceInterval `json:"interval"`
	Scope      ResourceScope    `json:"scope"`
	CPU        ResourceCPU      `json:"cpu"`
	Memory     ResourceCapacity `json:"memory"`
	Disk       ResourceCapacity `json:"disk"`
	Network    ResourceNetwork  `json:"network"`
}
type ResourceRequest struct {
	ID       domain.ID `json:"id"`
	WindowMS int       `json:"window_ms"`
	Deadline time.Time `json:"deadline"`
}
type ResourceResult struct {
	ID        domain.ID         `json:"id"`
	Snapshot  *ResourceSnapshot `json:"snapshot,omitempty"`
	ErrorCode string            `json:"error_code,omitempty"`
}
type ResourceMessage struct {
	Version   int              `json:"version"` // resource extension version, independent of base protocol
	Type      string           `json:"type"`
	MessageID domain.ID        `json:"message_id"`
	NodeID    domain.ID        `json:"node_id"`
	SessionID domain.ID        `json:"session_id"`
	SentAt    time.Time        `json:"sent_at"`
	Request   *ResourceRequest `json:"request,omitempty"`
	Result    *ResourceResult  `json:"result,omitempty"`
	CancelID  domain.ID        `json:"cancel_id,omitempty"`
}

var ErrResourceMessage = errors.New("invalid resource message")

func ResourceFrame(data []byte) bool {
	var v struct {
		Type string `json:"type"`
	}
	return json.Unmarshal(data, &v) == nil && strings.HasPrefix(v.Type, "resource_")
}
func DecodeResource(data []byte, node domain.ID) (ResourceMessage, error) {
	var v ResourceMessage
	if len(data) > MaxMessageBytes || !UniqueJSON(data) {
		return v, ErrResourceMessage
	}
	d := json.NewDecoder(bytes.NewReader(data))
	d.DisallowUnknownFields()
	if d.Decode(&v) != nil || d.Decode(new(any)) != io.EOF || v.Validate(node) != nil {
		return v, ErrResourceMessage
	}
	return v, nil
}
func (v ResourceMessage) Validate(node domain.ID) error {
	if v.Version != 1 || !v.MessageID.Valid() || !node.Valid() || v.NodeID != node || !v.SessionID.Valid() || v.SentAt.IsZero() {
		return ErrResourceMessage
	}
	switch v.Type {
	case "resource_welcome":
		if v.Request != nil || v.Result != nil || v.CancelID != "" {
			return ErrResourceMessage
		}
	case "resource_query":
		if v.Request == nil || v.Result != nil || v.CancelID != "" || !v.Request.ID.Valid() || v.Request.WindowMS < 250 || v.Request.WindowMS > 5000 || !v.Request.Deadline.After(v.SentAt) || v.Request.Deadline.Sub(v.SentAt) > 10*time.Second {
			return ErrResourceMessage
		}
	case "resource_cancel":
		if !v.CancelID.Valid() || v.Request != nil || v.Result != nil {
			return ErrResourceMessage
		}
	case "resource_result":
		if v.Result == nil || v.Request != nil || v.CancelID != "" || !v.Result.ID.Valid() || (v.Result.Snapshot == nil) == (v.Result.ErrorCode == "") {
			return ErrResourceMessage
		}
		if v.Result.Snapshot != nil && !v.Result.Snapshot.Valid() {
			return ErrResourceMessage
		}
		if v.Result.ErrorCode != "" {
			switch v.Result.ErrorCode {
			case "RESOURCE_UNAVAILABLE", "RESOURCE_BUSY", "RESOURCE_CANCELLED", "RESOURCE_EXPIRED":
			default:
				return ErrResourceMessage
			}
		}
	default:
		return ErrResourceMessage
	}
	return nil
}

func statusOK(s ResourceStatus) bool {
	if len(s.Reason) > 64 {
		return false
	}
	for _, c := range s.Reason {
		if !(c >= 'a' && c <= 'z' || c == '_') {
			return false
		}
	}
	return s.State == "available" && s.Reason == "" || s.State == "partial" || s.State == "unavailable" && s.Reason != ""
}
func number(v *float64, max float64) bool {
	return v != nil && !math.IsNaN(*v) && !math.IsInf(*v, 0) && *v >= 0 && *v <= max
}
func decimal(v *string) bool {
	if v == nil {
		return false
	}
	n, e := strconv.ParseUint(*v, 10, 64)
	return e == nil && strconv.FormatUint(n, 10) == *v
}
func capacityOK(v ResourceCapacity) bool {
	if !statusOK(v.ResourceStatus) || v.MeasuredAt.IsZero() {
		return false
	}
	if v.State != "available" {
		if v.State != "unavailable" {
			return false
		}
		return v.TotalBytes == nil && v.AvailableBytes == nil && v.UsedBytes == nil && v.UsedPercent == nil
	}
	if !decimal(v.TotalBytes) || !decimal(v.AvailableBytes) || !decimal(v.UsedBytes) || !number(v.UsedPercent, 100) {
		return false
	}
	t, _ := strconv.ParseUint(*v.TotalBytes, 10, 64)
	a, _ := strconv.ParseUint(*v.AvailableBytes, 10, 64)
	u, _ := strconv.ParseUint(*v.UsedBytes, 10, 64)
	return t > 0 && a <= t && u <= t && a <= t-u
}
func (v ResourceSnapshot) Valid() bool {
	if v.Contract != ResourceContract || !statusOK(v.ResourceStatus) || v.StartedAt.IsZero() || v.FinishedAt.Before(v.StartedAt) || v.Interval.StartedAt.IsZero() || v.Interval.EndedAt.IsZero() || math.IsNaN(v.Interval.ElapsedMS) || math.IsInf(v.Interval.ElapsedMS, 0) || v.Interval.ElapsedMS <= 0 || v.Interval.ElapsedMS > 10000 {
		return false
	}
	if v.Scope != (ResourceScope{"procfs_visible_all_cpus_not_cgroup_quota", "procfs_visible_system_not_process_rss", "filesystem_containing_agent_state_dir", "current_network_namespace_interfaces_not_subscription_usage"}) {
		return false
	}
	if !statusOK(v.CPU.ResourceStatus) || !capacityOK(v.Memory) || !capacityOK(v.Disk) || !statusOK(v.Network.ResourceStatus) || v.Network.Interfaces == nil || len(v.Network.Interfaces) > ResourceMaxInterfaces {
		return false
	}
	if v.CPU.State == "available" {
		if !number(v.CPU.UsagePercent, 100) || v.CPU.LogicalCPUs == nil || *v.CPU.LogicalCPUs < 1 || *v.CPU.LogicalCPUs > 1048576 {
			return false
		}
	} else if v.CPU.State != "unavailable" || v.CPU.UsagePercent != nil || v.CPU.LogicalCPUs != nil {
		return false
	}
	seen := map[int]bool{}
	badInterfaces := 0
	for _, n := range v.Network.Interfaces {
		if !statusOK(n.ResourceStatus) || !utf8.ValidString(n.Name) || len(n.Name) < 1 || len(n.Name) > 64 || n.Index < 1 || n.Index > 2147483647 || seen[n.Index] {
			return false
		}
		for _, c := range n.Name {
			if unicode.IsControl(c) || unicode.IsSpace(c) || c == '/' {
				return false
			}
		}
		seen[n.Index] = true
		if n.State == "available" {
			if !number(n.RXBytesPerSecond, math.MaxFloat64) || !number(n.TXBytesPerSecond, math.MaxFloat64) {
				return false
			}
		} else {
			if n.State != "unavailable" || n.RXBytesPerSecond != nil || n.TXBytesPerSecond != nil {
				return false
			}
			badInterfaces++
		}
	}
	switch v.Network.State {
	case "available":
		if badInterfaces != 0 {
			return false
		}
	case "partial":
		if badInterfaces == 0 || badInterfaces == len(v.Network.Interfaces) {
			return false
		}
	case "unavailable":
		if badInterfaces != len(v.Network.Interfaces) {
			return false
		}
	}
	bad := 0
	for _, s := range []ResourceStatus{v.CPU.ResourceStatus, v.Memory.ResourceStatus, v.Disk.ResourceStatus, v.Network.ResourceStatus} {
		if s.State != "available" {
			bad++
		}
	}
	if bad == 0 && v.State != "available" || bad > 0 && bad < 4 && v.State != "partial" || bad == 4 && v.Network.State == "partial" && v.State != "partial" || bad == 4 && v.Network.State == "unavailable" && v.State != "unavailable" {
		return false
	}
	return true
}
