package runtime

import (
	"context"
	"github.com/nicccce/meshstrata/internal/control"
	"github.com/nicccce/meshstrata/internal/controltest"
	"github.com/nicccce/meshstrata/internal/domain"
	"net"
	"net/http"
	"os"
	"testing"
	"time"
)

// Explicit opt-in: only the caller's private network namespace and locked kernel.
func TestRealUsageTwoEntriesSharedThreeHop(t *testing.T) {
	binary := os.Getenv("I03_MIHOMO_BINARY")
	if binary == "" {
		t.Skip("explicit locked kernel required")
	}
	if a, e := os.Readlink("/proc/self/ns/net"); e != nil {
		t.Fatal(e)
	} else if b, _ := os.Readlink("/proc/1/ns/net"); a == b {
		t.Fatal("private network namespace required")
	}
	ctx, cancel := context.WithTimeout(context.Background(), 60*time.Second)
	defer cancel()
	chain := localChain(t)
	var fixtures [3]*fixture
	var engines [3]*Runtime
	var probes [3]*Probes
	for i := 2; i >= 0; i-- {
		fixtures[i], engines[i], probes[i], _, _ = realV2Node(t, binary, chain[i])
		if i == 0 {
			chain[i].Listeners[0].Entry.ExpiresAt = fixtures[i].now.Add(time.Hour)
			second := chain[i].Listeners[0]
			auth := *second.Entry
			auth.EntryID = controltest.ID("entrytwo")
			auth.IdentityID = controltest.ID("identitytwo")
			second.Entry = &auth
			second.Socket.ListenerID = controltest.ID("listenertwo")
			second.Socket.Port = freeEndpoint(t, domain.SS2022)
			second.Socket.Credential.Ref = controltest.ID("credentialtwo")
			second.Socket.Credential.Password = randomPassword(t)
			chain[i].Listeners = append(chain[i].Listeners, second)
		}
		out, err := engines[i].Execute(ctx, fixtures[i].v2Command(chain[i]))
		if err != nil || out.Verification != domain.Verified {
			t.Fatal(i, out, err)
		}
	}
	q := control.UsageRequest{ID: controltest.ID("usagequery"), Entries: []control.UsageIdentity{}}
	for _, l := range chain[0].Listeners {
		q.Entries = append(q.Entries, control.UsageIdentity{EntryID: l.Entry.EntryID, IdentityID: l.Entry.IdentityID, Generation: l.Entry.Generation})
	}
	read := func() control.UsageSnapshot {
		t.Helper()
		q.Deadline = time.Now().Add(8 * time.Second)
		out, err := engines[0].QueryUsage(ctx, q)
		if err != nil || !out.Matches(q) {
			t.Fatal(out, err)
		}
		for _, e := range out.Entries {
			if e.State != "available" {
				t.Fatalf("unavailable: %+v", e)
			}
		}
		return out
	}
	idle := read()
	for _, e := range idle.Entries {
		if e.Stats.Connections != "0" {
			t.Fatal("nonempty idle", idle)
		}
	}
	echo, closeEcho, err := echoTarget(ctx, "tcp")
	if err != nil {
		t.Fatal(err)
	}
	defer closeEcho()
	a := holdV2(t, ctx, probes[0], chain[0].NodeID, chain[0].Listeners[0], echo)
	b := holdV2(t, ctx, probes[0], chain[0].NodeID, chain[0].Listeners[1], echo)
	both := read()
	for _, e := range both.Entries {
		if e.Stats.Connections != "1" || e.Stats.Uploaded == "0" || e.Stats.Downloaded == "0" {
			t.Fatal("wrong attribution", both)
		}
	}
	a.Close()
	waitFor(t, 3*time.Second, func() bool { return read().Entries[0].Stats.Connections == "0" })
	one := read()
	if one.Entries[1].Stats.Connections != "1" || !roundTrip(b) {
		t.Fatal("shared suffix mixed entries", one)
	}
	b.Close()
	waitFor(t, 3*time.Second, func() bool {
		v := read()
		return v.Entries[0].Stats.Connections == "0" && v.Entries[1].Stats.Connections == "0"
	})
	// A valid-looking API on a different process cannot fabricate a zero.
	// Replace only this fixture's socket path, then restore the original inode.
	path := fixtures[0].opts.SocketPath
	if err := os.Rename(path, path+".owned-original"); err != nil {
		t.Fatal(err)
	}
	listener, err := net.Listen("unix", path)
	if err != nil {
		t.Fatal(err)
	}
	server := &http.Server{Handler: http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) { _, _ = w.Write([]byte(`{"connections":[]}`)) })}
	go server.Serve(listener)
	q.Deadline = time.Now().Add(5 * time.Second)
	foreign, err := engines[0].QueryUsage(ctx, q)
	if err != nil || foreign.Entries[0].State != "unavailable" || foreign.Entries[0].Stats != nil {
		t.Fatal("foreign API fabricated zero", foreign, err)
	}
	server.Close()
	os.Remove(path)
	if err := os.Rename(path+".owned-original", path); err != nil {
		t.Fatal(err)
	}
	// A new generation cannot inherit an old listener's usage or a made-up zero.
	q.Entries[0].Generation++
	q.Deadline = time.Now().Add(5 * time.Second)
	unknown, err := engines[0].QueryUsage(ctx, q)
	if err != nil || unknown.Entries[0].State != "unavailable" || unknown.Entries[0].Stats != nil {
		t.Fatal("generation mismatch", unknown, err)
	}
	t.Log("locked real kernel: entry A/B same three-hop suffix, empty/active/close/empty, exact generation and peer ownership; no historical claim")
}
