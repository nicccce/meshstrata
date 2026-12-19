package controller

import (
	"bytes"
	"context"
	"crypto/sha256"
	"net"
	"testing"
	"time"

	"github.com/nicccce/meshstrata/internal/control"
)

func TestUDPProbeOnlyAnswersBoundedChallenges(t *testing.T) {
	server, err := net.ListenPacket("udp4", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	defer server.Close()
	ctx, cancel := context.WithCancel(t.Context())
	defer cancel()
	done := make(chan error, 1)
	go func() { done <- serveUDPProbe(ctx, server) }()
	client, err := net.Dial("udp4", server.LocalAddr().String())
	if err != nil {
		t.Fatal(err)
	}
	defer client.Close()
	request := bytes.Repeat([]byte{42}, control.SetupProbeSize)
	copy(request, control.SetupProbePrefix)
	digest := sha256.Sum256(request)
	for _, data := range [][]byte{request[:len(request)-1], append(bytes.Clone(request), 1), make([]byte, len(request)), digest[:], request} {
		if _, err := client.Write(data); err != nil {
			t.Fatal(err)
		}
	}
	var buf [128]byte
	client.SetReadDeadline(time.Now().Add(2 * time.Second))
	n, err := client.Read(buf[:])
	if err != nil || !bytes.Equal(buf[:n], digest[:]) {
		t.Fatal("expected only the valid frame's digest", n, err)
	}
	cancel()
	select {
	case err := <-done:
		if err != nil {
			t.Fatal(err)
		}
	case <-time.After(time.Second):
		t.Fatal("listener did not stop on cancellation")
	}
}
