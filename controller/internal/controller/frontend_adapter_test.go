package controller

import (
	"context"
	"encoding/json"
	"net"
	"net/http"
	"net/http/httptest"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/nicccce/meshstrata/controller/internal/storage"
	"github.com/nicccce/meshstrata/internal/config"
)

func TestFrontendCapabilitiesComposition(t *testing.T) {
	for _, v2 := range []bool{false, true} {
		w := httptest.NewRecorder()
		capabilitiesHandler("test-instance", v2).ServeHTTP(w, httptest.NewRequest("GET", "/api/v1/capabilities", nil))
		var p FrontendCapabilities
		if json.Unmarshal(w.Body.Bytes(), &p) != nil || p.Contract != "meshstrata.frontend.v1" || p.InstanceID != "test-instance" || !p.API.Auth || !p.API.Nodes || !p.API.Tasks || p.API.Routes != v2 || p.API.Preparation != v2 || p.API.Subscriptions != v2 || p.Journeys.NodeSetup != "unavailable" || p.Journeys.DualReality != "unavailable" || p.Journeys.CleanupStatus != "unavailable" {
			t.Fatal("capability composition differs")
		}
	}
}

// Opt-in Node consumer against the ordinary secure Controller + real SQLite.
// No successful state is injected into storage. Own loopback listener and temp files only.
func TestFrontendAdapterLoopback(t *testing.T) {
	if os.Getenv("MESHSTRATA_I04_ADAPTER") != "1" {
		t.Skip("set MESHSTRATA_I04_ADAPTER=1 with frontend dependencies installed")
	}
	ctx, cancel := context.WithTimeout(context.Background(), 90*time.Second)
	defer cancel()
	dir := t.TempDir()
	listener, err := net.Listen("tcp4", "127.0.0.1:0")
	if err != nil {
		t.Fatal("own loopback listener unavailable", err)
	}
	server := &httptest.Server{Listener: listener, Config: &http.Server{Handler: http.NotFoundHandler()}}
	defer server.Close()
	origin := "https://" + server.Listener.Addr().String()
	keys := filepath.Join(dir, "keys")
	cfg := config.Controller{Common: config.Common{StateDir: filepath.Join(dir, "state")}, Secure: &config.ControllerSecure{
		EnableV2: true, PublicOrigin: origin, TLSCertFile: filepath.Join(keys, "web-cert.pem"), TLSKeyFile: filepath.Join(keys, "web-key.pem"), WebCAFile: filepath.Join(keys, "web-ca.pem"),
		AllowedOrigins: []string{origin}, CurrentKeyID: "local", KeyFiles: map[string]string{"local": filepath.Join(keys, "master.key")}, BootstrapFile: filepath.Join(keys, "bootstrap.json"),
		ControllerURL: origin, ServerNames: []string{"127.0.0.1"},
	}}
	if err := PrepareLocal(ctx, cfg, strings.NewReader("")); err != nil {
		t.Fatal(err)
	}
	if err := os.MkdirAll(cfg.StateDir, 0700); err != nil {
		t.Fatal(err)
	}
	store, err := storage.Open(ctx, cfg.StateDir)
	if err != nil {
		t.Fatal(err)
	}
	defer store.Close()
	services, err := composeSecure(ctx, *cfg.Secure, store, http.NotFoundHandler())
	if err != nil {
		t.Fatal(err)
	}
	defer services.channel.Close()
	defer services.releases.Close()
	server.Config.Handler = services.admin
	server.TLS = services.webTLS
	server.StartTLS()
	// Bootstrap goes through its existing HTTPS/proof route, never a DB shortcut.
	const credentials = `{"username":"adapter_admin","password":"adapter-test-password-2026"}`
	if err = InitializeAdmin(ctx, cfg, strings.NewReader(credentials)); err != nil {
		t.Fatal(err)
	}
	script, err := filepath.Abs("../../web/scripts/check-live-controller.mjs")
	if err != nil {
		t.Fatal(err)
	}
	command := exec.CommandContext(ctx, "node", script)
	command.Env = append(os.Environ(), "NODE_EXTRA_CA_CERTS="+cfg.Secure.WebCAFile)
	input, _ := json.Marshal(map[string]string{"origin": origin, "username": "adapter_admin", "password": "adapter-test-password-2026"})
	command.Stdout = os.Stdout
	command.Stderr = os.Stderr
	command.Stdin = strings.NewReader(string(input))
	// Consumer emits a fixed summary only; never echo raw transport/auth failures.
	if err = command.Run(); err != nil {
		t.Fatal("live adapter consumer failed", err)
	}
	t.Log("ordinary secure Controller/SQLite: login/session/CSRF/capabilities/node create+rename/replay/409/task read/password revocation passed")
}
