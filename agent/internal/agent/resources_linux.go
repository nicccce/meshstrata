package agent

import (
	"context"
	"io"
	"strconv"
	"time"

	"github.com/nicccce/meshstrata/agent/internal/resources"
	"github.com/nicccce/meshstrata/internal/config"
	protocol "github.com/nicccce/meshstrata/internal/control"
)

// SampleResources is a local one-shot ResultAction. It neither opens the running
// Agent's state nor creates missing state, and never reads its stdin argument.
func SampleResources(ctx context.Context, cfg config.Agent, _ io.Reader) (any, error) {
	return resources.Sample(ctx, resources.Request{DiskPath: cfg.StateDir})
}

func collectResources(ctx context.Context, cfg config.Agent, q protocol.ResourceRequest) (protocol.ResourceSnapshot, error) {
	s, err := resources.Sample(ctx, resources.Request{DiskPath: cfg.StateDir, Window: time.Duration(q.WindowMS) * time.Millisecond})
	if err != nil {
		return protocol.ResourceSnapshot{}, err
	}
	status := func(s resources.Status) protocol.ResourceStatus {
		return protocol.ResourceStatus{State: s.State, Reason: s.Reason}
	}
	bytes := func(v *uint64) *string {
		if v == nil {
			return nil
		}
		s := strconv.FormatUint(*v, 10)
		return &s
	}
	out := protocol.ResourceSnapshot{ResourceStatus: status(s.Status), Contract: protocol.ResourceContract, StartedAt: s.StartedAt, FinishedAt: s.FinishedAt,
		Interval: protocol.ResourceInterval{StartedAt: s.Interval.StartedAt, EndedAt: s.Interval.EndedAt, ElapsedMS: s.Interval.ElapsedMS},
		Scope:    protocol.ResourceScope{CPU: s.Scope.CPU, Memory: s.Scope.Memory, Disk: s.Scope.Disk, Network: s.Scope.Network},
		CPU:      protocol.ResourceCPU{ResourceStatus: status(s.CPU.Status), UsagePercent: s.CPU.UsagePercent, LogicalCPUs: s.CPU.LogicalCPUs},
		Memory:   protocol.ResourceCapacity{ResourceStatus: status(s.Memory.Status), MeasuredAt: s.Memory.MeasuredAt, TotalBytes: bytes(s.Memory.TotalBytes), AvailableBytes: bytes(s.Memory.AvailableBytes), UsedBytes: bytes(s.Memory.UsedBytes), UsedPercent: s.Memory.UsedPercent},
		Disk:     protocol.ResourceCapacity{ResourceStatus: status(s.Disk.Status), MeasuredAt: s.Disk.MeasuredAt, TotalBytes: bytes(s.Disk.TotalBytes), AvailableBytes: bytes(s.Disk.AvailableBytes), UsedBytes: bytes(s.Disk.UsedBytes), UsedPercent: s.Disk.UsedPercent},
		Network:  protocol.ResourceNetwork{ResourceStatus: status(s.Network.Status), Interfaces: []protocol.ResourceInterface{}}}
	if len(s.Network.Interfaces) > protocol.ResourceMaxInterfaces {
		out.Network.ResourceStatus = protocol.ResourceStatus{State: "unavailable", Reason: "too_many_interfaces"}
		out.ResourceStatus = protocol.ResourceStatus{State: "partial"}
	} else {
		for _, n := range s.Network.Interfaces {
			out.Network.Interfaces = append(out.Network.Interfaces, protocol.ResourceInterface{ResourceStatus: status(n.Status), Name: n.Name, Index: n.Index, RXBytesPerSecond: n.RXBytesPerSecond, TXBytesPerSecond: n.TXBytesPerSecond})
		}
	}
	if out.CPU.State == "unavailable" && out.Memory.State == "unavailable" && out.Disk.State == "unavailable" && out.Network.State == "unavailable" {
		out.ResourceStatus = protocol.ResourceStatus{State: "unavailable", Reason: "all_sources_unavailable"}
	}
	return out, nil
}
