package runtime

import (
	"bytes"
	"context"
	"crypto/sha256"
	"net"
	"net/netip"
	"os"
	"testing"
	"time"

	"github.com/nicccce/meshstrata/internal/control"
	"github.com/nicccce/meshstrata/internal/controltest"
	"github.com/nicccce/meshstrata/internal/domain"
)

// Reserve both transports on one approved numeric target, as in Quickstart.
// Corrupt replies deliberately retain the right source address and port.
func dualCanary(t *testing.T, corrupt bool) netip.AddrPort {
	t.Helper()
	target, stop, err := echoTarget(t.Context(), "tcp")
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(stop)
	packet, err := net.ListenPacket("udp4", target)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { packet.Close() })
	go func() {
		var buf [control.SetupProbeSize + 1]byte
		for {
			n, addr, err := packet.ReadFrom(buf[:])
			if err != nil {
				return
			}
			if n == control.SetupProbeSize && bytes.HasPrefix(buf[:n], []byte(control.SetupProbePrefix)) {
				reply := sha256.Sum256(buf[:n])
				if corrupt {
					reply[0] ^= 1
				}
				_, _ = packet.WriteTo(reply[:], addr)
			}
		}
	}()
	return netip.MustParseAddrPort(target)
}

func udpChain(t *testing.T) [3]control.BundleV2 {
	t.Helper()
	chain := localChain(t)
	spec := control.SocketSpec{Address: "127.0.0.1", Transport: "tcp_udp", ServerNames: []string{}, ShortIDs: []string{}}
	for i := len(chain) - 1; i >= 0; i-- {
		l := &chain[i].Listeners[0]
		l.Socket.Transport, l.Tail.BusinessUDP = spec.Transport, true
		for j := range l.Tail.Hops {
			l.Tail.Hops[j].NodeConfig = controltest.Pin("socket", spec)
		}
		if l.Internal != nil {
			l.Internal.Digest, _ = l.Tail.Key()
			chain[i-1].Listeners[0].Forward.Next.Link = *l.Internal
		}
		if err := chain[i].Validate(); err != nil {
			t.Fatal(err)
		}
	}
	return chain
}

func TestRealV2UDPRejectsWrongReply(t *testing.T) {
	binary := os.Getenv("I03_MIHOMO_BINARY")
	if binary == "" {
		t.Skip("requires the locked Mihomo kernel")
	}
	ctx, cancel := context.WithTimeout(t.Context(), 30*time.Second)
	defer cancel()
	b := udpChain(t)[2]
	f, runtime, probes, process, _ := realV2Node(t, binary, b)
	probes.options.V2Canaries = []netip.AddrPort{dualCanary(t, true)}
	result, err := runtime.Execute(ctx, f.v2Command(b))
	if err != nil || !result.Applied || result.Verification == domain.Verified || result.EffectiveDigest != "" {
		t.Fatal("corrupt UDP reply was not rejected during apply", result, err)
	}
	if status, err := process.Status(ctx); err != nil || status.Running {
		t.Fatal("failed first apply left a managed kernel running", err)
	}
}
