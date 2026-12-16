package controller

import (
	"bytes"
	"context"
	"crypto/tls"
	"crypto/x509"
	"errors"
	"io"
	"net"
	"net/http"
	"net/http/httptest"
	"testing"
	"time"

	"github.com/nicccce/meshstrata/internal/control"
)

func TestSetupProbe(t *testing.T) {
	certs := httptest.NewTLSServer(nil)
	roots := x509.NewCertPool()
	roots.AddCert(certs.Certificate())
	certs.Close()
	ln, err := net.Listen("tcp4", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	defer ln.Close()
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	done := make(chan error, 1)
	go func() { done <- serveSetupProbe(ctx, ln, certs.TLS.Certificates) }()
	dial := func(t *testing.T) net.Conn {
		t.Helper()
		c, err := net.DialTimeout("tcp4", ln.Addr().String(), time.Second)
		if err != nil {
			t.Fatal(err)
		}
		t.Cleanup(func() { c.Close() })
		if err := c.SetDeadline(time.Now().Add(3 * time.Second)); err != nil {
			t.Fatal(err)
		}
		return c
	}
	frame := bytes.Repeat([]byte{0x42}, control.SetupProbeSize)
	copy(frame, control.SetupProbePrefix)
	t.Run("fragmented echo closes after one frame", func(t *testing.T) {
		c := dial(t)
		for _, chunk := range [][]byte{frame[:3], frame[3:]} {
			if _, err := c.Write(chunk); err != nil {
				t.Fatal(err)
			}
		}
		got, err := io.ReadAll(c)
		if err != nil || !bytes.Equal(got, frame) {
			t.Fatalf("echo returned %d bytes: %v", len(got), err)
		}
	})
	t.Run("incorrect prefix", func(t *testing.T) {
		c := dial(t)
		bad := bytes.Clone(frame)
		bad[2] ^= 1
		if _, err := c.Write(bad); err != nil {
			t.Fatal(err)
		}
		if n, err := c.Read(bad); n != 0 || !errors.Is(err, io.EOF) {
			t.Fatalf("received %d bytes: %v", n, err)
		}
	})
	for _, http2 := range []bool{false, true} {
		name := "http1"
		if http2 {
			name = "http2"
		}
		t.Run(name, func(t *testing.T) {
			transport := &http.Transport{
				ForceAttemptHTTP2: http2,
				TLSClientConfig:   &tls.Config{RootCAs: roots, MinVersion: tls.VersionTLS13, ServerName: "example.com"},
			}
			defer transport.CloseIdleConnections()
			client := &http.Client{Transport: transport, Timeout: 3 * time.Second}
			res, err := client.Get("https://" + ln.Addr().String() + "/api/v1/auth/session")
			if err != nil {
				t.Fatal(err)
			}
			defer res.Body.Close()
			body, err := io.ReadAll(res.Body)
			if err != nil || res.StatusCode != 200 || string(body) != "OK\n" || res.Header.Get("Set-Cookie") != "" || (res.ProtoMajor == 2) != http2 {
				t.Fatalf("unexpected %s response status %v, %q: %v", res.Proto, res.StatusCode, body, err)
			}
		})
	}
	// Start a partial request and wait for a subsequent peer to be accepted.
	blocked := dial(t)
	if _, err := blocked.Write(frame[:1]); err != nil {
		t.Fatal(err)
	}
	peer := dial(t)
	if _, err := peer.Write(frame); err != nil {
		t.Fatal(err)
	}
	if _, err := io.ReadFull(peer, bytes.Clone(frame)); err != nil {
		t.Fatal(err)
	}
	cancel()
	select {
	case err := <-done:
		if err != nil {
			t.Fatal(err)
		}
	case <-time.After(time.Second):
		t.Fatal("setup listener did not stop")
	}
	if n, err := blocked.Read(frame); n != 0 || err == nil || errors.Is(err, context.DeadlineExceeded) {
		t.Fatalf("connection not closed at shutdown: %d, %v", n, err)
	}
}
