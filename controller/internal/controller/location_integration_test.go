package controller

import (
	"context"
	"crypto/ecdsa"
	"crypto/elliptic"
	"crypto/rand"
	"crypto/x509"
	"crypto/x509/pkix"
	"encoding/json"
	"encoding/pem"
	"math/big"
	"net"
	"net/http"
	"net/http/httptest"
	"net/url"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"sync"
	"sync/atomic"
	"testing"
	"time"

	"github.com/nicccce/meshstrata/controller/internal/storage"
	"github.com/nicccce/meshstrata/controller/internal/webui"
	"github.com/nicccce/meshstrata/internal/config"
)

type isolatedLocationTransport struct {
	target *url.URL
	base   http.RoundTripper
	calls  *atomic.Int32
}

func (t isolatedLocationTransport) RoundTrip(r *http.Request) (*http.Response, error) {
	if r.URL.Scheme != "https" || r.URL.Host != "api.ipinfo.io" || !strings.HasPrefix(r.URL.Path, "/lookup/") || r.URL.RawQuery != "" {
		panic("unexpected provider destination")
	}
	t.calls.Add(1)
	clone := r.Clone(r.Context())
	u := *r.URL
	u.Scheme = t.target.Scheme
	u.Host = t.target.Host
	clone.URL = &u
	clone.Host = t.target.Host
	return t.base.RoundTrip(clone)
}

// This opt-in test runs the ordinary secure Controller composition/SQLite and
// embedded compiled pages. Only the provider transport is isolated to loopback.
func TestLocationCompiledPages(t *testing.T) {
	if os.Getenv("MESHSTRATA_B13_BROWSER") != "1" {
		t.Skip("set MESHSTRATA_B13_BROWSER=1 with compiled pages and local Chromium")
	}
	ctx, cancel := context.WithTimeout(context.Background(), 180*time.Second)
	defer cancel()
	output, err := filepath.Abs(os.Getenv("MESHSTRATA_B13_OUTPUT"))
	if err != nil || os.Getenv("MESHSTRATA_B13_OUTPUT") == "" {
		t.Fatal("fresh private output path required")
	}
	if err = os.Mkdir(output, 0700); err != nil {
		t.Fatal(err)
	}
	providerCalls := atomic.Int32{}
	raceStarted := atomic.Bool{}
	raceGate := make(chan struct{})
	var raceOnce sync.Once
	provider := httptest.NewTLSServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Method != "GET" || r.Header.Get("Authorization") != "Bearer owned-browser-provider-token" || r.URL.RawQuery != "" {
			w.WriteHeader(401)
			return
		}
		ip := strings.TrimPrefix(r.URL.Path, "/lookup/")
		w.Header().Set("Content-Type", "application/json")
		if ip == "1.1.1.1" {
			w.WriteHeader(429)
			w.Write([]byte(`{"secret":"owned-browser-provider-token"}`))
			return
		}
		if ip == "8.8.4.4" {
			raceStarted.Store(true)
			select {
			case <-raceGate:
			case <-r.Context().Done():
				return
			case <-time.After(20 * time.Second):
				w.WriteHeader(504)
				return
			}
		}
		if ip != "8.8.8.8" && ip != "8.8.4.4" {
			w.WriteHeader(400)
			return
		}
		json.NewEncoder(w).Encode(map[string]any{"ip": ip, "geo": map[string]string{"country": "Local Fixture", "city": "Controlled City"}})
	}))
	defer provider.Close()
	target, _ := url.Parse(provider.URL)
	listener, e := net.Listen("tcp4", "127.0.0.1:0")
	if e != nil {
		t.Fatal(e)
	}
	server := &httptest.Server{Listener: listener, Config: &http.Server{Handler: http.NotFoundHandler()}}
	defer server.Close()
	origin := "https://" + listener.Addr().String()
	dir := filepath.Join(output, "state")
	keys := filepath.Join(output, "keys")
	cfg := config.Controller{Common: config.Common{StateDir: dir}, Secure: &config.ControllerSecure{EnableV2: true, PublicOrigin: origin, TLSCertFile: filepath.Join(keys, "web-cert.pem"), TLSKeyFile: filepath.Join(keys, "web-key.pem"), WebCAFile: filepath.Join(keys, "web-ca.pem"), AllowedOrigins: []string{origin}, CurrentKeyID: "test", KeyFiles: map[string]string{"test": filepath.Join(keys, "master.key")}, BootstrapFile: filepath.Join(keys, "bootstrap.json"), ControllerURL: origin, ServerNames: []string{"127.0.0.1"}}}
	if e = PrepareLocal(ctx, cfg, strings.NewReader("")); e != nil {
		t.Fatal(e)
	}
	// Chromium in the pinned local runtime supports ECDSA browser identities.
	key, _ := ecdsa.GenerateKey(elliptic.P256(), rand.Reader)
	template := &x509.Certificate{SerialNumber: big.NewInt(13), Subject: pkix.Name{CommonName: "B13 owned loopback"}, NotBefore: time.Now().Add(-time.Minute), NotAfter: time.Now().Add(time.Hour), KeyUsage: x509.KeyUsageDigitalSignature | x509.KeyUsageCertSign, ExtKeyUsage: []x509.ExtKeyUsage{x509.ExtKeyUsageServerAuth}, IsCA: true, BasicConstraintsValid: true, IPAddresses: []net.IP{net.ParseIP("127.0.0.1")}}
	cert, e := x509.CreateCertificate(rand.Reader, template, template, &key.PublicKey, key)
	if e != nil {
		t.Fatal(e)
	}
	certPEM := pem.EncodeToMemory(&pem.Block{Type: "CERTIFICATE", Bytes: cert})
	keyRaw, _ := x509.MarshalPKCS8PrivateKey(key)
	for p, b := range map[string][]byte{cfg.Secure.TLSCertFile: certPEM, cfg.Secure.WebCAFile: certPEM, cfg.Secure.TLSKeyFile: pem.EncodeToMemory(&pem.Block{Type: "PRIVATE KEY", Bytes: keyRaw})} {
		if e = os.WriteFile(p, b, 0600); e != nil {
			t.Fatal(e)
		}
	}
	if e = os.MkdirAll(dir, 0700); e != nil {
		t.Fatal(e)
	}
	store, e := storage.Open(ctx, dir)
	if e != nil {
		t.Fatal(e)
	}
	defer store.Close()
	files, e := webui.Embedded()
	if e != nil {
		t.Fatal(e)
	}
	base, e := webui.Handler(files)
	if e != nil {
		t.Fatal(e)
	}
	services, e := composeSecureWithLocationTransport(ctx, *cfg.Secure, store, base, isolatedLocationTransport{target, provider.Client().Transport, &providerCalls})
	if e != nil {
		t.Fatal(e)
	}
	defer services.channel.Close()
	defer services.releases.Close()
	go services.enrollment.RunLocations(ctx)
	server.Config.Handler = http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		services.admin.ServeHTTP(w, r)
		if r.Method == "PATCH" && strings.HasSuffix(r.URL.Path, "/metadata") && raceStarted.Load() {
			raceOnce.Do(func() { close(raceGate) })
		}
	})
	server.TLS = services.webTLS
	server.StartTLS()
	password := "owned-B13-browser-password-2026"
	if e = InitializeAdmin(ctx, cfg, strings.NewReader(`{"username":"admin","password":"`+password+`"}`)); e != nil {
		t.Fatal(e)
	}
	root, e := filepath.Abs("../../..")
	if e != nil {
		t.Fatal(e)
	}
	input, _ := json.Marshal(map[string]string{"root": root, "output": output, "origin": origin, "password": password, "web_cert_file": cfg.Secure.TLSCertFile})
	inputFile := filepath.Join(output, "browser-input.json")
	if e = os.WriteFile(inputFile, input, 0600); e != nil {
		t.Fatal(e)
	}
	command := exec.CommandContext(ctx, "node", filepath.Join(root, "scripts/integration/b13/automatic-browser.mjs"), inputFile)
	command.Env = append(os.Environ(), "LD_LIBRARY_PATH="+filepath.Join(root, ".local/browser-check/libs/usr/lib/x86_64-linux-gnu"), "FONTCONFIG_FILE="+filepath.Join(root, ".local/browser-check/fonts.conf"))
	log, e := command.CombinedOutput()
	if writeErr := os.WriteFile(filepath.Join(output, "browser.log"), log, 0600); writeErr != nil {
		t.Fatal(writeErr)
	}
	if e != nil {
		t.Fatal("compiled page acceptance failed; see private browser result", e)
	}
	if providerCalls.Load() != 4 {
		t.Fatal("expected exactly four isolated lookups (success + concurrent manual + two explicit rate-limit attempts); cache/manual/public-IP boundary", providerCalls.Load())
	}
	t.Log("real HTTPS Controller, SQLite, compiled bilingual pages and four loopback-only provider requests passed")
}
