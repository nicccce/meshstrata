package clientconfig

import (
	"context"
	"encoding/json"
	"fmt"
	"net"
	"net/http"
	"net/http/httptest"
	"net/url"
	"os"
	"os/exec"
	"path/filepath"
	"testing"
	"time"

	"github.com/nicccce/meshstrata/controller/internal/stage3"
)

func loopbackPort(t *testing.T) int {
	t.Helper()
	l, err := net.Listen("tcp4", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	defer l.Close()
	return l.Addr().(*net.TCPAddr).Port
}

func runMihomo(t *testing.T, binary string, cfg fields, port int) {
	t.Helper()
	dir := t.TempDir()
	path := filepath.Join(dir, "config.json")
	data, err := json.Marshal(cfg)
	if err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(path, data, 0600); err != nil {
		t.Fatal(err)
	}
	ctx, cancel := context.WithCancel(t.Context())
	cmd := exec.CommandContext(ctx, binary, "-d", dir, "-f", path)
	if err := cmd.Start(); err != nil {
		cancel()
		t.Fatal(err)
	}
	t.Cleanup(func() { cancel(); _ = cmd.Wait() })
	deadline := time.Now().Add(4 * time.Second)
	for time.Now().Before(deadline) {
		c, err := net.DialTimeout("tcp4", fmt.Sprintf("127.0.0.1:%d", port), 100*time.Millisecond)
		if err == nil {
			c.Close()
			return
		}
		time.Sleep(20 * time.Millisecond)
	}
	t.Fatal("Mihomo listener not ready")
}

// Only the client can resolve direct.test, only the SS server can resolve
// via.direct.test. The HTTP origin, both kernels and all sockets are local.
func TestPinnedMihomoSplitTraffic(t *testing.T) {
	if os.Getenv("B07_MIHOMO_LOOPBACK") != "1" {
		t.Skip("requires local TCP sockets")
	}
	binary := pinnedMihomo(t)
	origin := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { w.WriteHeader(http.StatusNoContent) }))
	defer origin.Close()
	in, _, _ := input(t)
	in.Snapshot.Entries, in.Secrets = in.Snapshot.Entries[:1], in.Secrets[:1]
	in.Snapshot.Preferences.Mode = "system_proxy"
	in.Snapshot.Preferences.AutoSelect = true
	in.Snapshot.Preferences.GroupByExit = false
	in.Snapshot.Entries[0].Name = "香港 1"
	profile(t, &in, "DOMAIN,via.direct.test,PROXY\nDOMAIN-SUFFIX,direct.test,DIRECT\nMATCH,REJECT")
	serverPort := loopbackPort(t)
	entry := &in.Snapshot.Entries[0]
	entry.Endpoint.Port = uint16(serverPort)
	runMihomo(t, binary, fields{
		"listeners": []fields{{"name": "fixture", "type": "shadowsocks", "listen": "127.0.0.1", "port": serverPort, "udp": false, "cipher": entry.Endpoint.Cipher, "password": in.Secrets[0].Credential.Password}},
		"hosts":     fields{"via.direct.test": "127.0.0.1", "direct.test": "127.0.0.2"},
		"rules":     []string{"DOMAIN,via.direct.test,DIRECT", "MATCH,REJECT"},
	}, serverPort)
	b, _ := NewBuilder(stage3.ClientOptions{})
	out, err := b.BuildFull(in)
	if err != nil {
		t.Fatal(err)
	}
	cfg := decoded(t, out)
	clientPort := loopbackPort(t)
	cfg["mixed-port"] = clientPort
	cfg["hosts"] = fields{entry.Endpoint.Host: "127.0.0.1", "direct.test": "127.0.0.1", "blocked.test": "127.0.0.1"}
	// Keep the periodic url-test / fallback probes on the test host.
	for _, g := range cfg["proxy-groups"].([]any) {
		if group := g.(fields); group["url"] != nil {
			group["url"] = origin.URL
		}
	}
	runMihomo(t, binary, cfg, clientPort)
	client := http.Client{Timeout: 2 * time.Second, Transport: &http.Transport{
		Proxy: http.ProxyURL(&url.URL{Scheme: "http", Host: fmt.Sprintf("127.0.0.1:%d", clientPort)}), DisableKeepAlives: true}}
	for _, host := range []string{"direct.test", "via.direct.test", "blocked.test"} {
		resp, err := client.Get(fmt.Sprintf("http://%s:%d/", host, origin.Listener.Addr().(*net.TCPAddr).Port))
		ok := err == nil && resp.StatusCode == http.StatusNoContent
		if resp != nil {
			resp.Body.Close()
		}
		if ok != (host != "blocked.test") {
			t.Errorf("wrong route for %s: success=%t, err=%v", host, ok, err)
		}
	}
}
