// Package resources reads Linux aggregate counters only when explicitly called.
// It owns no ticker, listener, cache, background goroutine or persistent state.
package resources

import (
	"context"
	"errors"
	"path/filepath"
	"sort"
	"time"
)

const (
	DefaultWindow = time.Second
	MinWindow     = 250 * time.Millisecond
	MaxWindow     = 5 * time.Second
)

var ErrRequest = errors.New("RESOURCE_SAMPLE_INVALID_REQUEST")

type Request struct {
	// DiskPath is supplied by trusted local configuration, never by a remote UI.
	DiskPath string
	Window   time.Duration // zero selects DefaultWindow
}

type Status struct {
	State  string `json:"state"` // available, partial, unavailable
	Reason string `json:"reason,omitempty"`
}

type Interval struct {
	StartedAt time.Time `json:"started_at"`
	EndedAt   time.Time `json:"ended_at"`
	ElapsedMS float64   `json:"elapsed_ms"`
}

type CPU struct {
	Status
	UsagePercent *float64 `json:"usage_percent"`
	LogicalCPUs  *int     `json:"logical_cpus"`
}

type Memory struct {
	Status
	MeasuredAt     time.Time `json:"measured_at"`
	TotalBytes     *uint64   `json:"total_bytes"`
	AvailableBytes *uint64   `json:"available_bytes"`
	UsedBytes      *uint64   `json:"used_bytes"`
	UsedPercent    *float64  `json:"used_percent"`
}

type Disk struct {
	Status
	MeasuredAt     time.Time `json:"measured_at"`
	Path           string    `json:"path"`
	TotalBytes     *uint64   `json:"total_bytes"`
	FreeBytes      *uint64   `json:"free_bytes"`
	AvailableBytes *uint64   `json:"available_bytes"`
	UsedBytes      *uint64   `json:"used_bytes"`
	UsedPercent    *float64  `json:"used_percent"`
}

type Interface struct {
	Status
	Name             string   `json:"name"`
	Index            int      `json:"index"`
	RXBytes          *uint64  `json:"rx_bytes"`
	TXBytes          *uint64  `json:"tx_bytes"`
	RXBytesPerSecond *float64 `json:"rx_bytes_per_second"`
	TXBytesPerSecond *float64 `json:"tx_bytes_per_second"`
}

type Network struct {
	Status
	Interfaces []Interface `json:"interfaces"`
}

type Scope struct {
	CPU     string `json:"cpu"`
	Memory  string `json:"memory"`
	Disk    string `json:"disk"`
	Network string `json:"network"`
}

type Snapshot struct {
	Status
	Contract          string    `json:"contract"`
	StartedAt         time.Time `json:"started_at"`
	FinishedAt        time.Time `json:"finished_at"`
	RequestedWindowMS int64     `json:"requested_window_ms"`
	Interval          Interval  `json:"interval"` // CPU and network counter window
	Scope             Scope     `json:"scope"`
	CPU               CPU       `json:"cpu"`
	Memory            Memory    `json:"memory"`
	Disk              Disk      `json:"disk"`
	Network           Network   `json:"network"`
}

type cpuCounters struct {
	ticks    [8]uint64 // guest/guest_nice are already included in user/nice
	cores    int
	topology string
}
type netCounter struct {
	name   string
	rx, tx uint64
	ok     bool
}
type frame struct {
	cpu    cpuCounters
	cpuErr error
	net    map[int]netCounter
	netErr error
	at     time.Time
}
type reader struct {
	cpu    func() (cpuCounters, error)
	net    func() (map[int]netCounter, error)
	memory func() Memory
	disk   func(string) Disk
	now    func() time.Time
	wait   func(context.Context, time.Duration) error
}

func ptr[T any](v T) *T                { return &v }
func available() Status                { return Status{State: "available"} }
func unavailable(reason string) Status { return Status{State: "unavailable", Reason: reason} }

// Sample performs one bounded-window read without contacting Controller/Mihomo.
// Cancellation discards the incomplete result. Missing counters remain null.
func Sample(ctx context.Context, request Request) (Snapshot, error) {
	return sample(ctx, request, reader{readCPU, readNetwork, readMemory, readDisk, time.Now, wait})
}

func wait(ctx context.Context, duration time.Duration) error {
	t := time.NewTimer(duration)
	defer t.Stop()
	select {
	case <-ctx.Done():
		return ctx.Err()
	case <-t.C:
		return ctx.Err()
	}
}

func capture(ctx context.Context, r reader) (frame, error) {
	var f frame
	if err := ctx.Err(); err != nil {
		return f, err
	}
	f.cpu, f.cpuErr = r.cpu()
	if err := ctx.Err(); err != nil {
		return frame{}, err
	}
	f.net, f.netErr = r.net()
	f.at = r.now()
	return f, ctx.Err()
}

func sample(ctx context.Context, q Request, r reader) (Snapshot, error) {
	if q.Window == 0 {
		q.Window = DefaultWindow
	}
	if q.Window < MinWindow || q.Window > MaxWindow || !filepath.IsAbs(q.DiskPath) || filepath.Clean(q.DiskPath) != q.DiskPath {
		return Snapshot{}, ErrRequest
	}
	if err := ctx.Err(); err != nil {
		return Snapshot{}, err
	}
	out := Snapshot{Contract: "meshstrata.agent.resources.v1", StartedAt: r.now().UTC(), RequestedWindowMS: q.Window.Milliseconds(),
		Scope: Scope{"procfs_visible_all_cpus_not_cgroup_quota", "procfs_visible_system_not_process_rss", "filesystem_containing_agent_state_dir", "current_network_namespace_interfaces_not_subscription_usage"}}
	a, err := capture(ctx, r)
	if err != nil {
		return Snapshot{}, err
	}
	if err = r.wait(ctx, q.Window); err != nil {
		return Snapshot{}, err
	}
	b, err := capture(ctx, r)
	if err != nil {
		return Snapshot{}, err
	}
	seconds := b.at.Sub(a.at).Seconds() // monotonic time, independent of wall-clock correction
	out.Interval = Interval{a.at.UTC(), b.at.UTC(), seconds * 1000}
	out.CPU = cpuDelta(a, b, seconds)
	out.Network = networkDelta(a, b, seconds)
	out.Memory = r.memory()
	out.Memory.MeasuredAt = r.now().UTC()
	if err = ctx.Err(); err != nil {
		return Snapshot{}, err
	}
	out.Disk = r.disk(q.DiskPath)
	out.Disk.Path, out.Disk.MeasuredAt = q.DiskPath, r.now().UTC()
	if err = ctx.Err(); err != nil {
		return Snapshot{}, err
	}
	out.FinishedAt = r.now().UTC()
	out.Status = available()
	bad := 0
	for _, s := range []Status{out.CPU.Status, out.Memory.Status, out.Disk.Status, out.Network.Status} {
		if s.State != "available" {
			bad++
		}
	}
	if bad != 0 {
		out.Status = Status{State: "partial"}
	}
	if bad == 4 && out.Network.State == "unavailable" {
		out.Status = unavailable("all_sources_unavailable")
	}
	return out, nil
}

func cpuDelta(a, b frame, seconds float64) CPU {
	bad := func(reason string) CPU { return CPU{Status: unavailable(reason)} }
	if a.cpuErr != nil || b.cpuErr != nil {
		return bad("cpu_counters_unavailable")
	}
	if seconds <= 0 {
		return bad("invalid_interval")
	}
	if a.cpu.cores != b.cpu.cores || a.cpu.topology != b.cpu.topology {
		return bad("cpu_topology_changed")
	}
	var delta [8]uint64
	var total uint64
	for i, v := range b.cpu.ticks {
		if v < a.cpu.ticks[i] {
			return bad("counter_reset")
		}
		delta[i] = v - a.cpu.ticks[i]
		if ^uint64(0)-total < delta[i] {
			return bad("invalid_counters")
		}
		total += delta[i]
	}
	if total == 0 {
		return bad("no_cpu_ticks")
	}
	busy := total - delta[3] - delta[4] // idle and iowait do not count as execution
	return CPU{Status: available(), UsagePercent: ptr(float64(busy) / float64(total) * 100), LogicalCPUs: ptr(b.cpu.cores)}
}

func networkDelta(a, b frame, seconds float64) Network {
	out := Network{Status: available(), Interfaces: []Interface{}}
	if a.netErr != nil || b.netErr != nil {
		out.Status = unavailable("network_counters_unavailable")
		return out
	}
	indices := map[int]bool{}
	for i := range a.net {
		indices[i] = true
	}
	for i := range b.net {
		indices[i] = true
	}
	order := make([]int, 0, len(indices))
	for i := range indices {
		order = append(order, i)
	}
	sort.Ints(order)
	bad := 0
	for _, i := range order {
		start, had := a.net[i]
		end, has := b.net[i]
		name := end.name
		if !has {
			name = start.name
		}
		v := Interface{Status: available(), Name: name, Index: i}
		if has && end.ok {
			v.RXBytes, v.TXBytes = ptr(end.rx), ptr(end.tx)
		}
		reason := ""
		switch {
		case !had:
			reason = "interface_appeared"
		case !has:
			reason = "interface_disappeared"
		case start.name != end.name:
			reason = "interface_changed"
		case !start.ok || !end.ok:
			reason = "interface_counters_unavailable"
		case seconds <= 0:
			reason = "invalid_interval"
		case end.rx < start.rx || end.tx < start.tx:
			reason = "counter_reset"
		}
		if reason != "" {
			v.Status = unavailable(reason)
			bad++
		} else {
			v.RXBytesPerSecond = ptr(float64(end.rx-start.rx) / seconds)
			v.TXBytesPerSecond = ptr(float64(end.tx-start.tx) / seconds)
		}
		out.Interfaces = append(out.Interfaces, v)
	}
	if bad != 0 {
		out.Status = Status{State: "partial"}
	}
	if bad != 0 && bad == len(out.Interfaces) {
		out.Status = unavailable("no_comparable_interfaces")
	}
	return out
}
