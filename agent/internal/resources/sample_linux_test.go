package resources

import (
	"context"
	"encoding/json"
	"errors"
	"math"
	"net"
	"strings"
	"testing"
	"time"

	"golang.org/x/sys/unix"
)

func fixture() (reader, *[4]int) {
	calls := new([4]int)
	now := time.Date(2026, 12, 5, 1, 2, 3, 0, time.UTC)
	r := reader{
		cpu: func() (cpuCounters, error) {
			calls[0]++
			return cpuCounters{ticks: [8]uint64{uint64(calls[0]) * 100, 0, 0, uint64(calls[0]) * 100}, cores: 2}, nil
		},
		net: func() (map[int]netCounter, error) {
			calls[1]++
			return map[int]netCounter{3: {name: "eth0", rx: uint64(calls[1]) * 2000, tx: uint64(calls[1]) * 1000, ok: true}}, nil
		},
		memory: func() Memory { calls[2]++; return parseMemory("MemTotal: 100 kB\nMemAvailable: 40 kB\n") },
		disk: func(string) Disk {
			calls[3]++
			return diskStats(unix.Statfs_t{Bsize: 1024, Blocks: 100, Bfree: 70, Bavail: 60})
		},
		now:  func() time.Time { return now },
		wait: func(context.Context, time.Duration) error { now = now.Add(2 * time.Second); return nil },
	}
	return r, calls
}

func TestSampleActualWindowUnitsAndNoPersistentCollection(t *testing.T) {
	r, calls := fixture()
	out, err := sample(context.Background(), Request{DiskPath: "/agent-state", Window: time.Second}, r)
	if err != nil {
		t.Fatal(err)
	}
	if *calls != [4]int{2, 2, 1, 1} {
		t.Fatalf("not a single on-demand collection: %v", *calls)
	}
	if out.State != "available" || out.RequestedWindowMS != 1000 || out.Interval.ElapsedMS != 2000 || !out.Interval.EndedAt.Equal(out.Interval.StartedAt.Add(2*time.Second)) {
		t.Fatalf("interval: %+v", out)
	}
	if *out.CPU.UsagePercent != 50 || *out.CPU.LogicalCPUs != 2 {
		t.Fatalf("CPU: %+v", out.CPU)
	}
	if *out.Memory.TotalBytes != 102400 || *out.Memory.UsedBytes != 61440 || *out.Memory.UsedPercent != 60 {
		t.Fatalf("memory: %+v", out.Memory)
	}
	if *out.Disk.UsedBytes != 30720 || *out.Disk.AvailableBytes != 61440 || *out.Disk.FreeBytes != 71680 || *out.Disk.UsedPercent != 30 {
		t.Fatalf("disk: %+v", out.Disk)
	}
	n := out.Network.Interfaces[0]
	if *n.RXBytesPerSecond != 1000 || *n.TXBytesPerSecond != 500 {
		t.Fatalf("must use actual two-second window: %+v", n)
	}
}

func TestSampleCancellationAndInputValidationReadNothingFurther(t *testing.T) {
	for _, early := range []bool{true, false} {
		r, calls := fixture()
		ctx, cancel := context.WithCancel(context.Background())
		if early {
			cancel()
		} else {
			r.wait = func(context.Context, time.Duration) error { cancel(); return ctx.Err() }
		}
		out, err := sample(ctx, Request{DiskPath: "/state"}, r)
		if !errors.Is(err, context.Canceled) || out.Contract != "" {
			t.Fatalf("published canceled snapshot: %+v %v", out, err)
		}
		want := [4]int{}
		if !early {
			want = [4]int{1, 1, 0, 0}
		}
		if *calls != want {
			t.Fatalf("sampling after cancellation: %v", *calls)
		}
		cancel()
	}
	for _, q := range []Request{{DiskPath: "relative"}, {DiskPath: "/state/../other"}, {DiskPath: "/state", Window: MinWindow - time.Nanosecond}, {DiskPath: "/state", Window: MaxWindow + time.Nanosecond}} {
		r, calls := fixture()
		if _, err := sample(context.Background(), q, r); !errors.Is(err, ErrRequest) || *calls != [4]int{} {
			t.Fatalf("invalid request sampled: %+v %v", q, err)
		}
	}
}

func TestWaitCancellationDoesNotWaitForWindow(t *testing.T) {
	ctx, cancel := context.WithCancel(context.Background())
	timer := time.AfterFunc(10*time.Millisecond, cancel)
	defer timer.Stop()
	defer cancel()
	start := time.Now()
	if err := wait(ctx, MaxWindow); !errors.Is(err, context.Canceled) {
		t.Fatal(err)
	}
	if time.Since(start) > time.Second {
		t.Fatal("cancellation waited for sampling window")
	}
}

func TestCPUGuestExclusionCounterResetAndHotplug(t *testing.T) {
	a, err := parseCPU("cpu 100 1 2 200 3 4 5 6 99999 99999\ncpu0 0\ncpu1 0\n")
	if err != nil {
		t.Fatal(err)
	}
	b, err := parseCPU("cpu 110 1 2 210 3 4 5 6 999999 999999\ncpu0 0\ncpu1 0\n")
	if err != nil {
		t.Fatal(err)
	}
	if got := cpuDelta(frame{cpu: a}, frame{cpu: b}, 1); got.State != "available" || *got.UsagePercent != 50 {
		t.Fatalf("guest counted twice: %+v", got)
	}
	for _, change := range []func(*cpuCounters){
		func(v *cpuCounters) { v.ticks[4] = 2 }, // Linux iowait may decrease: retain unavailable
		func(v *cpuCounters) { v.cores = 3 },
		func(v *cpuCounters) { v.topology = "cpu0,cpu2" },
		func(v *cpuCounters) { v.ticks = a.ticks },
	} {
		v := b
		change(&v)
		got := cpuDelta(frame{cpu: a}, frame{cpu: v}, 1)
		if got.State != "unavailable" || got.UsagePercent != nil {
			t.Fatalf("invented CPU value: %+v", got)
		}
	}
	if got := cpuDelta(frame{cpu: cpuCounters{cores: 1}}, frame{cpu: cpuCounters{cores: 1, ticks: [8]uint64{math.MaxUint64, 1}}}, 1); got.Reason != "invalid_counters" {
		t.Fatalf("overflow: %+v", got)
	}
	for _, raw := range []string{"", "cpu 1 2\ncpu0 0", "cpu -1 0 0 0 0 0 0 0\ncpu0 0", "cpu 0 0 0 0 0 0 0 0"} {
		if _, err := parseCPU(raw); err == nil {
			t.Fatalf("invalid CPU accepted: %q", raw)
		}
	}
}

func TestMemoryMissingAndDiskRangesRemainUnavailable(t *testing.T) {
	for _, raw := range []string{"MemTotal: 100 kB\nMemFree: 30 kB", "MemTotal: 0 kB\nMemAvailable: 0 kB", "MemTotal: 1 kB\nMemAvailable: 2 kB", "MemTotal: 18446744073709551615 kB\nMemAvailable: 0 kB", "MemTotal: 10 MB\nMemAvailable: 0 kB", "MemTotal: 1 kB\nMemTotal: 1 kB\nMemAvailable: 0 kB"} {
		v := parseMemory(raw)
		if v.State != "unavailable" || v.UsedPercent != nil || v.AvailableBytes != nil {
			t.Fatalf("invented memory value: %+v", v)
		}
	}
	for _, s := range []unix.Statfs_t{{}, {Bsize: 1, Blocks: 1, Bfree: 2}, {Bsize: 1, Blocks: 10, Bfree: 2, Bavail: 3}, {Bsize: 4096, Blocks: math.MaxUint64}} {
		if v := diskStats(s); v.State != "unavailable" || v.UsedPercent != nil {
			t.Fatalf("invalid disk accepted: %+v", v)
		}
	}
	if v := readDisk(t.TempDir() + "/absent"); v.State != "unavailable" || v.TotalBytes != nil {
		t.Fatalf("missing path became zero: %+v", v)
	}
}

func TestNetworkRatesResetMissingInterfacesAndValidZero(t *testing.T) {
	start := frame{net: map[int]netCounter{1: {name: "lo", rx: 100, tx: 200, ok: true}}}
	for _, tc := range []struct {
		reason string
		end    frame
	}{
		{"counter_reset", frame{net: map[int]netCounter{1: {name: "lo", rx: 99, tx: 300, ok: true}}}},
		{"interface_changed", frame{net: map[int]netCounter{1: {name: "renamed", rx: 200, tx: 300, ok: true}}}},
		{"interface_disappeared", frame{net: map[int]netCounter{}}},
		{"interface_counters_unavailable", frame{net: map[int]netCounter{1: {name: "lo"}}}},
	} {
		v := networkDelta(start, tc.end, 1).Interfaces[0]
		if v.Reason != tc.reason || v.RXBytesPerSecond != nil || v.TXBytesPerSecond != nil {
			t.Fatalf("invented rate: %+v", v)
		}
	}
	end := frame{net: map[int]netCounter{1: {name: "lo", rx: 100, tx: 200, ok: true}, 2: {name: "new", ok: true}}}
	v := networkDelta(start, end, 1)
	if v.State != "partial" || *v.Interfaces[0].RXBytesPerSecond != 0 || v.Interfaces[1].Reason != "interface_appeared" {
		t.Fatalf("zero/missing conflated: %+v", v)
	}
	if v := networkDelta(frame{netErr: errCounters}, end, 1); v.State != "unavailable" || len(v.Interfaces) != 0 {
		t.Fatalf("lost first frame: %+v", v)
	}
	if v := networkDelta(start, start, 0).Interfaces[0]; v.Reason != "invalid_interval" || v.RXBytesPerSecond != nil {
		t.Fatalf("zero interval: %+v", v)
	}
	raw := "Inter-| Receive | Transmit\n face |bytes packets errs drop fifo frame compressed multicast|bytes packets errs drop fifo colls carrier compressed\n eth0: 100 0 0 0 0 0 0 0 200 0 0 0 0 0 0 0\n lo: bad 0 0 0 0 0 0 0 200 0 0 0 0 0 0 0\n"
	parsed, err := parseNetwork(raw, []net.Interface{{Index: 2, Name: "eth0"}, {Index: 1, Name: "lo"}, {Index: 3, Name: "missing"}})
	if err != nil || !parsed[2].ok || parsed[2].rx != 100 || parsed[1].ok || parsed[3].ok {
		t.Fatalf("interface data lost/zeroed: %+v %v", parsed, err)
	}
}

func TestSamplePartialJSONKeepsUnknownNull(t *testing.T) {
	r, _ := fixture()
	r.cpu = func() (cpuCounters, error) { return cpuCounters{}, errCounters }
	r.memory = func() Memory { return Memory{Status: unavailable("memory_counters_unavailable")} }
	out, err := sample(context.Background(), Request{DiskPath: "/state"}, r)
	if err != nil || out.State != "partial" || out.Network.State != "available" || out.Disk.State != "available" {
		t.Fatalf("partial failure lost healthy metrics: %+v %v", out, err)
	}
	data, err := json.Marshal(out)
	if err != nil || !strings.Contains(string(data), `"usage_percent":null`) || !strings.Contains(string(data), `"available_bytes":null`) {
		t.Fatalf("unknown values encoded as zero: %s %v", data, err)
	}
}

func TestResourceFullUtilizationRemainsWithinPercentRange(t *testing.T) {
	// Multiplying by 100 before division rounds this uint64 to >100%.
	const large = uint64(8655628691030458796)
	cpu := cpuDelta(frame{cpu: cpuCounters{cores: 1}}, frame{cpu: cpuCounters{cores: 1, ticks: [8]uint64{large}}}, 1)
	disk := diskStats(unix.Statfs_t{Bsize: 1, Blocks: large})
	mem := parseMemory("MemTotal: 8452762393584432 kB\nMemAvailable: 0 kB\n")
	for _, percent := range []*float64{cpu.UsagePercent, disk.UsedPercent, mem.UsedPercent} {
		if percent == nil || *percent != 100 {
			t.Fatalf("invalid 100%%: %v", percent)
		}
	}
}
