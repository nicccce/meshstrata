package control

import (
	"strings"
	"time"
)

const (
	TrafficHistoryPath = "/control/v1/usage/history"
	TrafficMaxRows     = 128
	TrafficMaxDelta    = uint64(1 << 50)
	TrafficReportBytes = 64 << 10
)

// TrafficReport contains deltas for the minute ending at Slot. Agent keeps
// connection counters locally. A nil counter pair marks a missing baseline.
type TrafficReport struct {
	Slot       int64              `json:"slot"`
	NetworkOK  bool               `json:"network_ok"`
	EntriesOK  bool               `json:"entries_ok"`
	Interfaces []TrafficInterface `json:"interfaces"`
	Entries    []TrafficEntry     `json:"entries"`
}

type TrafficInterface struct {
	Name             string  `json:"name"`
	ReceivedBytes    *uint64 `json:"received_bytes"`
	TransmittedBytes *uint64 `json:"transmitted_bytes"`
}

type TrafficEntry struct {
	UsageIdentity
	UploadedBytes   *uint64 `json:"uploaded_bytes"`
	DownloadedBytes *uint64 `json:"downloaded_bytes"`
}

func TrafficSlot(at time.Time) int64 { return at.Unix() / 60 }

func (r TrafficReport) Valid() bool {
	if r.Slot <= 0 || r.Interfaces == nil || r.Entries == nil ||
		len(r.Interfaces) > TrafficMaxRows || len(r.Entries) > TrafficMaxRows ||
		!r.NetworkOK && len(r.Interfaces) != 0 || !r.EntriesOK && len(r.Entries) != 0 {
		return false
	}
	interfaces := make(map[string]bool, len(r.Interfaces))
	for _, row := range r.Interfaces {
		if !TrafficInterfaceName(row.Name) || interfaces[row.Name] || !validTrafficPair(row.ReceivedBytes, row.TransmittedBytes) {
			return false
		}
		interfaces[row.Name] = true
	}
	entries := make(map[UsageIdentity]bool, len(r.Entries))
	for _, row := range r.Entries {
		if !row.UsageIdentity.Valid() || entries[row.UsageIdentity] || !validTrafficPair(row.UploadedBytes, row.DownloadedBytes) {
			return false
		}
		entries[row.UsageIdentity] = true
	}
	return true
}

func TrafficInterfaceName(name string) bool {
	return len(name) > 0 && len(name) <= 15 && name != "." && name != ".." && !strings.ContainsFunc(name, func(c rune) bool {
		return !(c >= 'a' && c <= 'z' || c >= 'A' && c <= 'Z' || c >= '0' && c <= '9' || c == '_' || c == '-' || c == '.')
	})
}

func validTrafficPair(a, b *uint64) bool {
	return a == nil && b == nil || a != nil && b != nil && *a <= TrafficMaxDelta && *b <= TrafficMaxDelta
}
