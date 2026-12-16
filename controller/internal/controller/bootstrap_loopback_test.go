package controller

import (
	"context"
	"crypto/tls"
	"net/http"
	"net/http/httptest"
	"path/filepath"
	"strings"
	"testing"

	"github.com/nicccce/meshstrata/internal/config"
)

func TestInitializeBehindProxy(t *testing.T) {
	const domain = "admin.example.invalid"
	const origin = "https://" + domain
	dir := filepath.Join(t.TempDir(), "keys")
	key := func(name string) string { return filepath.Join(dir, name) }
	s := &config.ControllerSecure{
		BootstrapLoopback: true, AllowedOrigins: []string{origin}, ServerNames: []string{domain},
		TLSCertFile: key("web-cert.pem"), TLSKeyFile: key("web-key.pem"), WebCAFile: key("web-ca.pem"),
		CurrentKeyID: "test", KeyFiles: map[string]string{"test": key("master.key")}, BootstrapFile: key("bootstrap.json"),
	}
	cfg := config.Controller{Secure: s}
	ctx := context.Background()
	if err := PrepareLocal(ctx, cfg, nil); err != nil {
		t.Fatal(err)
	}
	cert, err := tls.LoadX509KeyPair(s.TLSCertFile, s.TLSKeyFile)
	if err != nil {
		t.Fatal(err)
	}
	server := httptest.NewUnstartedServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Host != domain || r.TLS.ServerName != domain || r.Header.Get("Origin") != origin ||
			r.Header.Get("X-Meshstrata-Bootstrap") == "" || r.URL.Path != "/api/v1/auth/initialize" {
			t.Error("incorrect bootstrap request")
		}
		w.WriteHeader(http.StatusNoContent)
	}))
	server.TLS = &tls.Config{Certificates: []tls.Certificate{cert}}
	server.StartTLS()
	defer server.Close()
	cfg.ListenAddress = server.Listener.Addr().String()
	if err := InitializeAdmin(ctx, cfg, strings.NewReader("{}")); err != nil {
		t.Fatal(err)
	}
	s.AllowedOrigins = []string{"https://wrong.example.invalid"}
	if err := InitializeAdmin(ctx, cfg, strings.NewReader("{}")); err == nil {
		t.Fatal("accepted wrong certificate name")
	}
	cfg.ListenAddress = "0.0.0.0:8443"
	if err := InitializeAdmin(ctx, cfg, strings.NewReader("{}")); err == nil || !strings.Contains(err.Error(), "loopback") {
		t.Fatal("accepted non-loopback listener")
	}
}
