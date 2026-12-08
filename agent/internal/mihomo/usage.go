package mihomo

import (
	"context"
	"encoding/json"
	"io"
	"net"
	"net/http"
	"strconv"

	protocol "github.com/nicccce/meshstrata/internal/control"
	"golang.org/x/sys/unix"
)

// UsageConnection never leaves the runtime. Destinations, credentials and process
// metadata are not retained even in this local projection.
type UsageConnection struct {
	ID, ListenerID string
	Stats          protocol.UsageStats
}

func (a *Adapter) UsageConnections(ctx context.Context, c Candidate, pid int) ([]UsageConnection, error) {
	if err := a.binary(ctx); err != nil {
		return nil, err
	}
	before, err := a.Inspect(ctx, c, pid)
	if err != nil {
		return nil, err
	}
	for _, l := range before.Listeners {
		if l.Listening.Status != Succeeded {
			return nil, ErrInspection
		}
	}
	// Inspect alone proves business socket ownership, not ownership of the API.
	// This query additionally authenticates the Unix peer PID; TCP API deployments
	// remain unavailable rather than reading a different process's statistics.
	if a.o.TCPAddress != "" {
		return nil, ErrInspection
	}
	tr := &http.Transport{DisableKeepAlives: true, MaxResponseHeaderBytes: 8192}
	defer tr.CloseIdleConnections()
	tr.DialContext = func(ctx context.Context, _, _ string) (net.Conn, error) {
		if privateDir(a.o.WorkDir) != nil || noLinks(a.o.SocketPath) != nil {
			return nil, ErrPath
		}
		c, err := (&net.Dialer{}).DialContext(ctx, "unix", a.o.SocketPath)
		if err != nil {
			return nil, err
		}
		u, ok := c.(*net.UnixConn)
		if !ok {
			c.Close()
			return nil, ErrInspection
		}
		raw, err := u.SyscallConn()
		if err != nil {
			c.Close()
			return nil, err
		}
		var cred *unix.Ucred
		var ce error
		err = raw.Control(func(fd uintptr) { cred, ce = unix.GetsockoptUcred(int(fd), unix.SOL_SOCKET, unix.SO_PEERCRED) })
		if err != nil || ce != nil || cred == nil || int(cred.Pid) != pid {
			c.Close()
			return nil, ErrInspection
		}
		return c, nil
	}
	client := &http.Client{Transport: tr, Timeout: a.o.Timeout, CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}
	req, err := http.NewRequestWithContext(ctx, "GET", "http://mihomo/connections", nil)
	if err != nil {
		return nil, err
	}
	req.Header.Set("Authorization", "Bearer "+a.o.Secret)
	resp, err := client.Do(req)
	if err != nil {
		return nil, err
	}
	defer resp.Body.Close()
	raw, err := io.ReadAll(io.LimitReader(resp.Body, a.o.MaxResponseBytes+1))
	if err != nil {
		return nil, err
	}
	defer clear(raw)
	if int64(len(raw)) > a.o.MaxResponseBytes {
		return nil, ErrLimit
	}
	if resp.StatusCode != 200 {
		return nil, ErrAPI
	}
	out, err := decodeUsageConnections(raw)
	if err != nil {
		return nil, err
	}
	after, err := a.Inspect(ctx, c, pid)
	if err != nil || before.ProcessStart == "" || before.ProcessStart != after.ProcessStart {
		return nil, ErrInspection
	}
	return out, nil
}
func decodeUsageConnections(raw []byte) ([]UsageConnection, error) {
	if !protocol.UniqueJSON(raw) {
		return nil, ErrAPI
	}
	var root struct {
		Connections json.RawMessage `json:"connections"`
	}
	if json.Unmarshal(raw, &root) != nil || len(root.Connections) == 0 {
		return nil, ErrAPI
	}
	var wire []struct {
		ID       string `json:"id"`
		Metadata struct {
			Name string `json:"inboundName"`
		} `json:"metadata"`
		Upload   json.RawMessage `json:"upload"`
		Download json.RawMessage `json:"download"`
	}
	if json.Unmarshal(root.Connections, &wire) != nil || len(wire) > 4096 {
		return nil, ErrLimit
	}
	out := make([]UsageConnection, 0, len(wire))
	seen := map[string]bool{}
	for _, v := range wire {
		if !safeConnectionID(v.ID) || seen[v.ID] || v.Metadata.Name == "" || len(v.Metadata.Name) > 128 {
			return nil, ErrInspection
		}
		seen[v.ID] = true
		up, e := usageCounter(v.Upload)
		if e != nil {
			return nil, e
		}
		down, e := usageCounter(v.Download)
		if e != nil || ^uint64(0)-up < down {
			return nil, ErrAPI
		}
		out = append(out, UsageConnection{v.ID, v.Metadata.Name, protocol.UsageStats{Connections: "1", Uploaded: strconv.FormatUint(up, 10), Downloaded: strconv.FormatUint(down, 10), Total: strconv.FormatUint(up+down, 10)}})
	}
	return out, nil
}
func usageCounter(raw json.RawMessage) (uint64, error) {
	n, e := strconv.ParseUint(string(raw), 10, 64)
	if e != nil || strconv.FormatUint(n, 10) != string(raw) {
		return 0, ErrAPI
	}
	return n, nil
}
