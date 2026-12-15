package resources

import (
	"bufio"
	"errors"
	"io"
	"net"
	"os"
	"sort"
	"strconv"
	"strings"

	"golang.org/x/sys/unix"
)

var errCounters = errors.New("unavailable Linux counters")

func proc(path string) ([]byte, error) {
	f, err := os.Open(path)
	if err != nil {
		return nil, err
	}
	defer f.Close()
	b, err := io.ReadAll(io.LimitReader(f, (1<<20)+1))
	if err != nil || len(b) > 1<<20 {
		return nil, errCounters
	}
	return b, nil
}

func readCPU() (cpuCounters, error) {
	b, err := proc("/proc/stat")
	if err != nil {
		return cpuCounters{}, err
	}
	return parseCPU(string(b))
}

func parseCPU(raw string) (cpuCounters, error) {
	var out cpuCounters
	seen := map[string]bool{}
	found := false
	s := bufio.NewScanner(strings.NewReader(raw))
	for s.Scan() {
		fields := strings.Fields(s.Text())
		if len(fields) == 0 {
			continue
		}
		if fields[0] == "cpu" {
			if found || len(fields) < 9 {
				return out, errCounters
			}
			found = true
			for i := range out.ticks {
				v, err := strconv.ParseUint(fields[i+1], 10, 64)
				if err != nil {
					return out, errCounters
				}
				out.ticks[i] = v
			}
		} else if strings.HasPrefix(fields[0], "cpu") {
			i, err := strconv.Atoi(strings.TrimPrefix(fields[0], "cpu"))
			if err != nil || i < 0 || seen[fields[0]] {
				return out, errCounters
			}
			seen[fields[0]] = true
			out.cores++
		}
	}
	if s.Err() != nil || !found || out.cores == 0 {
		return out, errCounters
	}
	names := make([]string, 0, len(seen))
	for name := range seen {
		names = append(names, name)
	}
	sort.Strings(names)
	out.topology = strings.Join(names, ",")
	return out, nil
}

func readMemory() Memory {
	b, err := proc("/proc/meminfo")
	if err != nil {
		return Memory{Status: unavailable("memory_counters_unavailable")}
	}
	return parseMemory(string(b))
}

func parseMemory(raw string) Memory {
	bad := func(reason string) Memory { return Memory{Status: unavailable(reason)} }
	values := map[string]uint64{}
	for _, line := range strings.Split(raw, "\n") {
		fields := strings.Fields(line)
		if len(fields) == 0 || (fields[0] != "MemTotal:" && fields[0] != "MemAvailable:") {
			continue
		}
		if _, ok := values[fields[0]]; ok {
			return bad("invalid_memory_counters")
		}
		if len(fields) != 3 || fields[2] != "kB" {
			return bad("invalid_memory_counters")
		}
		n, err := strconv.ParseUint(fields[1], 10, 64)
		if err != nil || n > ^uint64(0)/1024 {
			return bad("invalid_memory_counters")
		}
		values[fields[0]] = n * 1024
	}
	total, exists := values["MemTotal:"]
	if !exists || total == 0 {
		return bad("memory_total_unavailable")
	}
	avail, exists := values["MemAvailable:"]
	if !exists {
		return bad("memory_available_unavailable")
	}
	if avail > total {
		return bad("invalid_memory_counters")
	}
	used := total - avail
	return Memory{Status: available(), TotalBytes: ptr(total), AvailableBytes: ptr(avail), UsedBytes: ptr(used), UsedPercent: ptr(float64(used) / float64(total) * 100)}
}

func readDisk(path string) Disk {
	var s unix.Statfs_t
	if unix.Statfs(path, &s) != nil {
		return Disk{Status: unavailable("disk_stat_unavailable")}
	}
	return diskStats(s)
}

func diskStats(s unix.Statfs_t) Disk {
	bad := Disk{Status: unavailable("invalid_disk_counters")}
	if s.Bsize <= 0 || s.Blocks == 0 || s.Bfree > s.Blocks || s.Bavail > s.Bfree {
		return bad
	}
	block := uint64(s.Bsize)
	if s.Blocks > ^uint64(0)/block {
		return bad
	}
	total, free, avail := s.Blocks*block, s.Bfree*block, s.Bavail*block
	used := total - free
	return Disk{Status: available(), TotalBytes: ptr(total), FreeBytes: ptr(free), AvailableBytes: ptr(avail), UsedBytes: ptr(used), UsedPercent: ptr(float64(used) / float64(total) * 100)}
}

func readNetwork() (map[int]netCounter, error) {
	interfaces, err := net.Interfaces()
	if err != nil || len(interfaces) > 4096 {
		return nil, errCounters
	}
	b, err := proc("/proc/net/dev")
	if err != nil {
		return nil, err
	}
	return parseNetwork(string(b), interfaces)
}

// NetworkCounter is a local observation of one interface, keyed by kernel index.
type NetworkCounter struct {
	Name  string
	Index int
	RX    uint64
	TX    uint64
	Valid bool
}

// NetworkCounters returns cumulative interface byte counters without sampling
// CPU, sleeping, or transmitting the counters to another process.
func NetworkCounters() ([]NetworkCounter, error) {
	rows, err := readNetwork()
	if err != nil {
		return nil, err
	}
	out := make([]NetworkCounter, 0, len(rows))
	for index, row := range rows {
		out = append(out, NetworkCounter{Name: row.name, Index: index, RX: row.rx, TX: row.tx, Valid: row.ok})
	}
	sort.Slice(out, func(i, j int) bool { return out[i].Index < out[j].Index })
	return out, nil
}

func parseNetwork(raw string, interfaces []net.Interface) (map[int]netCounter, error) {
	lines := strings.Split(raw, "\n")
	if len(lines) < 3 || !strings.Contains(lines[0], "Inter-") || !strings.Contains(lines[1], "bytes") {
		return nil, errCounters
	}
	byName := map[string]netCounter{}
	for _, line := range lines[2:] {
		if strings.TrimSpace(line) == "" {
			continue
		}
		i := strings.LastIndex(line, ":")
		if i < 1 {
			return nil, errCounters
		}
		name := strings.TrimSpace(line[:i])
		if _, exists := byName[name]; exists {
			return nil, errCounters
		}
		fields := strings.Fields(line[i+1:])
		v := netCounter{name: name}
		if len(fields) == 16 {
			rx, e1 := strconv.ParseUint(fields[0], 10, 64)
			tx, e2 := strconv.ParseUint(fields[8], 10, 64)
			v.rx, v.tx, v.ok = rx, tx, e1 == nil && e2 == nil
		}
		byName[name] = v
	}
	out := map[int]netCounter{}
	for _, iface := range interfaces {
		if iface.Index <= 0 || iface.Name == "" {
			return nil, errCounters
		}
		if _, exists := out[iface.Index]; exists {
			return nil, errCounters
		}
		v, ok := byName[iface.Name]
		if !ok {
			v = netCounter{name: iface.Name}
		}
		out[iface.Index] = v
	}
	return out, nil
}
