package agent

import (
	"bytes"
	"context"
	"crypto/tls"
	"encoding/json"
	"errors"
	"io"
	"net/http"
	"net/url"
	"sort"
	"strconv"
	"time"

	"github.com/nicccce/meshstrata/agent/internal/resources"
	execution "github.com/nicccce/meshstrata/agent/internal/runtime"
	"github.com/nicccce/meshstrata/internal/control"
)

type trafficConnection struct {
	identity             control.UsageIdentity
	uploaded, downloaded uint64
}

type trafficSampler struct {
	lastNetworkSlot, lastEntrySlot int64
	interfaces                     map[int]resources.NetworkCounter
	process                        string
	listeners                      map[string]control.UsageIdentity
	connections                    map[string]trafficConnection
}

func (s *trafficSampler) network(slot int64, rows []resources.NetworkCounter, err error) ([]control.TrafficInterface, bool) {
	if err != nil || len(rows) > control.TrafficMaxRows {
		s.lastNetworkSlot = 0
		return []control.TrafficInterface{}, false
	}
	next := make(map[int]resources.NetworkCounter, len(rows))
	out := make([]control.TrafficInterface, 0, len(rows))
	seen := make(map[string]bool, len(rows))
	for _, row := range rows {
		if !control.TrafficInterfaceName(row.Name) || row.Index <= 0 || seen[row.Name] {
			s.lastNetworkSlot = 0
			return []control.TrafficInterface{}, false
		}
		if _, exists := next[row.Index]; exists {
			s.lastNetworkSlot = 0
			return []control.TrafficInterface{}, false
		}
		seen[row.Name] = true
		next[row.Index] = row
		value := control.TrafficInterface{Name: row.Name}
		prior, ok := s.interfaces[row.Index]
		if ok && prior.Name == row.Name && prior.Valid && row.Valid && slot == s.lastNetworkSlot+1 && row.RX >= prior.RX && row.TX >= prior.TX {
			rx, tx := row.RX-prior.RX, row.TX-prior.TX
			if rx <= control.TrafficMaxDelta && tx <= control.TrafficMaxDelta {
				value.ReceivedBytes, value.TransmittedBytes = &rx, &tx
			}
		}
		out = append(out, value)
	}
	s.interfaces, s.lastNetworkSlot = next, slot
	return out, true
}

func (s *trafficSampler) entries(slot int64, snapshot execution.TrafficSnapshot, err error) ([]control.TrafficEntry, bool) {
	if err != nil || len(snapshot.Listeners) > control.TrafficMaxRows || snapshot.ProcessStart == "" {
		s.lastEntrySlot = 0
		return []control.TrafficEntry{}, false
	}
	out := make([]control.TrafficEntry, 0, len(snapshot.Listeners))
	byIdentity := make(map[control.UsageIdentity]int, len(snapshot.Listeners))
	continuous := slot == s.lastEntrySlot+1 && snapshot.ProcessStart == s.process
	for listener, id := range snapshot.Listeners {
		if !id.Valid() {
			s.lastEntrySlot = 0
			return []control.TrafficEntry{}, false
		}
		if _, exists := byIdentity[id]; exists {
			s.lastEntrySlot = 0
			return []control.TrafficEntry{}, false
		}
		row := control.TrafficEntry{UsageIdentity: id}
		if old, ok := s.listeners[listener]; continuous && ok && old == id {
			var up, down uint64
			row.UploadedBytes, row.DownloadedBytes = &up, &down
		}
		byIdentity[id] = len(out)
		out = append(out, row)
	}
	next := make(map[string]trafficConnection, len(snapshot.Connections))
	for _, connection := range snapshot.Connections {
		identity, ok := snapshot.Listeners[connection.ListenerID]
		if !ok {
			continue // internal links are never included in entry usage
		}
		up, err1 := strconv.ParseUint(connection.Stats.Uploaded, 10, 64)
		down, err2 := strconv.ParseUint(connection.Stats.Downloaded, 10, 64)
		if err1 != nil || err2 != nil || connection.ID == "" {
			s.lastEntrySlot = 0
			return []control.TrafficEntry{}, false
		}
		if _, exists := next[connection.ID]; exists {
			s.lastEntrySlot = 0
			return []control.TrafficEntry{}, false
		}
		next[connection.ID] = trafficConnection{identity: identity, uploaded: up, downloaded: down}
		row := &out[byIdentity[identity]]
		if row.UploadedBytes == nil {
			continue
		}
		if previous, ok := s.connections[connection.ID]; ok {
			if previous.identity != identity || up < previous.uploaded || down < previous.downloaded {
				row.UploadedBytes, row.DownloadedBytes = nil, nil
				continue
			}
			up -= previous.uploaded
			down -= previous.downloaded
		}
		if up > control.TrafficMaxDelta-*row.UploadedBytes || down > control.TrafficMaxDelta-*row.DownloadedBytes {
			row.UploadedBytes, row.DownloadedBytes = nil, nil
			continue
		}
		*row.UploadedBytes += up
		*row.DownloadedBytes += down
	}
	s.lastEntrySlot, s.process, s.listeners, s.connections = slot, snapshot.ProcessStart, snapshot.Listeners, next
	sort.Slice(out, func(i, j int) bool { return out[i].EntryID < out[j].EntryID })
	return out, true
}

func sendTraffic(ctx context.Context, client *http.Client, endpoint string, report control.TrafficReport) (int, error) {
	if !report.Valid() {
		return 0, errors.New("invalid traffic report")
	}
	raw, err := json.Marshal(report)
	if err != nil || len(raw) > control.TrafficReportBytes {
		return 0, errors.New("invalid traffic report")
	}
	req, err := http.NewRequestWithContext(ctx, http.MethodPost, endpoint, bytes.NewReader(raw))
	if err != nil {
		return 0, err
	}
	req.Header.Set("Content-Type", "application/json")
	resp, err := client.Do(req)
	if err != nil {
		return 0, err
	}
	defer resp.Body.Close()
	_, _ = io.Copy(io.Discard, io.LimitReader(resp.Body, 4096))
	if resp.StatusCode != http.StatusOK && resp.StatusCode != http.StatusNoContent {
		return resp.StatusCode, errors.New("traffic report rejected")
	}
	return resp.StatusCode, nil
}

func sendTrafficWithRetry(ctx context.Context, client *http.Client, endpoint string, report control.TrafficReport) {
	status, err := sendTraffic(ctx, client, endpoint, report)
	if err != nil && (status == 0 || status >= 500) && ctx.Err() == nil {
		_, _ = sendTraffic(ctx, client, endpoint, report)
	}
}

// runTraffic makes one bounded local observation per minute. A failed upload is
// represented by a missing slot at the Controller; no local traffic is replayed.
func runTraffic(ctx context.Context, controller string, tlsConfig func() (*tls.Config, error), runtime *execution.Runtime) {
	u, err := url.Parse(controller)
	if err != nil || u.Scheme != "https" || u.Host == "" {
		return
	}
	u.Path, u.RawQuery, u.Fragment = control.TrafficHistoryPath, "", ""
	sampler := &trafficSampler{}
	last := int64(0)
	for ctx.Err() == nil {
		now := time.Now()
		slot := control.TrafficSlot(now)
		if slot > last {
			last = slot
			readCtx, cancel := context.WithTimeout(ctx, 10*time.Second)
			rows, netErr := resources.NetworkCounters()
			interfaces, networkOK := sampler.network(slot, rows, netErr)
			var snapshot execution.TrafficSnapshot
			entryErr := errors.New("runtime unavailable")
			if runtime != nil {
				snapshot, entryErr = runtime.ReadTraffic(readCtx)
			}
			entries, entriesOK := sampler.entries(slot, snapshot, entryErr)
			config, configErr := tlsConfig()
			if configErr == nil && config != nil && !config.InsecureSkipVerify && config.RootCAs != nil && config.ServerName != "" && len(config.Certificates) != 0 {
				transport := &http.Transport{TLSClientConfig: config.Clone(), TLSHandshakeTimeout: 5 * time.Second, ResponseHeaderTimeout: 5 * time.Second}
				client := &http.Client{Transport: transport, Timeout: 10 * time.Second, CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}
				report := control.TrafficReport{Slot: slot, NetworkOK: networkOK, EntriesOK: entriesOK, Interfaces: interfaces, Entries: entries}
				sendTrafficWithRetry(readCtx, client, u.String(), report)
				transport.CloseIdleConnections()
			}
			cancel()
		}
		delay := time.Until(time.Unix((slot+1)*60, 0))
		if delay < time.Second {
			delay = time.Second
		}
		timer := time.NewTimer(delay)
		select {
		case <-ctx.Done():
			timer.Stop()
			return
		case <-timer.C:
		}
	}
}
