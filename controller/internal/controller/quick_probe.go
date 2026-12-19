package controller

import (
	"bytes"
	"context"
	"crypto/sha256"
	"crypto/tls"
	"errors"
	"io"
	"log"
	"net"
	"net/http"
	"sync"
	"time"

	"github.com/nicccce/meshstrata/internal/control"
)

// Only answer fixed-size marked challenges. A short digest cannot itself
// trigger a reply. Keep a global bound without retaining peer addresses.
func serveUDPProbe(ctx context.Context, conn net.PacketConn) error {
	stop := context.AfterFunc(ctx, func() { conn.Close() })
	defer stop()
	var buf [control.SetupProbeSize + 1]byte
	var reset time.Time
	var remaining int
	for {
		n, peer, err := conn.ReadFrom(buf[:])
		if err != nil {
			if ctx.Err() != nil {
				return nil
			}
			return err
		}
		if n != control.SetupProbeSize || !bytes.HasPrefix(buf[:n], []byte(control.SetupProbePrefix)) {
			continue
		}
		now := time.Now()
		if !now.Before(reset) {
			reset, remaining = now.Add(time.Second), 128
		}
		if remaining > 0 {
			remaining--
			reply := sha256.Sum256(buf[:n])
			_, _ = conn.WriteTo(reply[:], peer)
		}
	}
}

// The setup listener shares only the web certificate. It has no administrative
// handlers, session keys, redirects or access to Controller state.
func serveSetupProbe(ctx context.Context, ln net.Listener, certs []tls.Certificate) error {
	srv := &http.Server{
		TLSConfig:         &tls.Config{Certificates: certs, MinVersion: tls.VersionTLS13},
		HTTP2:             &http.HTTP2Config{MaxConcurrentStreams: 4},
		ReadHeaderTimeout: 5 * time.Second,
		ReadTimeout:       5 * time.Second,
		WriteTimeout:      5 * time.Second,
		IdleTimeout:       5 * time.Second,
		MaxHeaderBytes:    8 << 10,
		// Non-TLS probes end at the handshake boundary with EOF.
		ErrorLog: log.New(io.Discard, "", 0),
		Handler: http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
			w.Header().Set("Content-Type", "text/plain; charset=utf-8")
			io.WriteString(w, "OK\n")
		}),
	}
	stopped := make(chan struct{})
	stop := context.AfterFunc(ctx, func() {
		srv.Close()
		close(stopped)
	})
	err := srv.ServeTLS(&probeListener{Listener: ln, slots: make(chan struct{}, 64)}, "", "")
	if stop() {
		srv.Close()
	} else {
		<-stopped
	}
	if errors.Is(err, http.ErrServerClosed) {
		return nil
	}
	return err
}

type probeListener struct {
	net.Listener
	slots chan struct{}
}

func (l *probeListener) Accept() (net.Conn, error) {
	for {
		c, err := l.Listener.Accept()
		if err != nil {
			return nil, err
		}
		select {
		case l.slots <- struct{}{}:
			return &probeConn{Conn: c, slots: l.slots}, nil
		default:
			c.Close()
		}
	}
}

type probeConn struct {
	net.Conn
	slots   chan struct{}
	release sync.Once
	tls     bool
}

func (c *probeConn) Close() error {
	err := c.Conn.Close()
	c.release.Do(func() { <-c.slots })
	return err
}

// Classify in the first read, after net/http installs handshake deadlines and
// registers the connection for shutdown. A slow peer cannot stall Accept.
func (c *probeConn) Read(p []byte) (int, error) {
	if c.tls || len(p) == 0 {
		return c.Conn.Read(p)
	}
	if _, err := io.ReadFull(c.Conn, p[:1]); err != nil {
		return 0, err
	}
	if p[0] == 0x16 { // TLS handshake record
		c.tls = true
		return 1, nil
	}
	var frame [control.SetupProbeSize]byte
	frame[0] = p[0]
	if frame[0] == control.SetupProbePrefix[0] {
		if _, err := io.ReadFull(c.Conn, frame[1:]); err == nil && bytes.HasPrefix(frame[:], []byte(control.SetupProbePrefix)) {
			c.Conn.Write(frame[:])
		}
	}
	return 0, io.EOF
}
