package agent

import (
	"bytes"
	"context"
	"crypto/ecdh"
	"crypto/rand"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"errors"
	"io"
	"log/slog"
	"net"
	"net/netip"
	"net/url"
	"os"
	"path/filepath"
	"reflect"
	"slices"
	"strconv"
	"sync"
	"time"

	"github.com/nicccce/meshstrata/agent/internal/checkpoint"
	channel "github.com/nicccce/meshstrata/agent/internal/control"
	execution "github.com/nicccce/meshstrata/agent/internal/runtime"
	"github.com/nicccce/meshstrata/internal/config"
	"github.com/nicccce/meshstrata/internal/control"
	"github.com/nicccce/meshstrata/internal/domain"
	"github.com/nicccce/meshstrata/internal/localstate"
)

var errSetupPolicy = errors.New("LOCAL_POLICY_DENIED")
var errSetupLocal = errors.New("SETUP_LOCAL_MISMATCH")

type setupInput struct {
	Contract        string            `json:"contract"`
	Plan            control.SetupPlan `json:"plan"`
	EnrollmentToken string            `json:"enrollment_token"`
}
type setupMaterial struct {
	NodeID  domain.ID            `json:"node_id"`
	Reality control.SetupReality `json:"reality"`
	Private string               `json:"private"`
}
type setupCheckpoint struct {
	Plan    control.SetupPlan     `json:"plan"`
	Report  control.SetupReport   `json:"report"`
	Receipt *control.SetupReceipt `json:"receipt"`
}
type setupOutbox struct {
	mu   sync.Mutex
	dir  *checkpoint.PrivateDir
	data setupCheckpoint
}

func setupDir(cfg config.Agent) (*checkpoint.PrivateDir, error) {
	p := filepath.Join(cfg.StateDir, "setup")
	e := os.Mkdir(p, 0700)
	if e != nil && !errors.Is(e, os.ErrExist) {
		return nil, e
	}
	d, e := checkpoint.OpenPrivateDir(p)
	if e != nil {
		return nil, e
	}
	root, e := checkpoint.OpenPrivateDir(cfg.StateDir)
	if e != nil {
		d.Close()
		return nil, e
	}
	e = root.Sync()
	root.Close()
	if e != nil {
		d.Close()
		return nil, e
	}
	return d, nil
}

func openSetupOutbox(cfg config.Agent) (*setupOutbox, error) {
	d, e := setupDir(cfg)
	if e != nil {
		return nil, e
	}
	raw, e := d.Read("outbox.json", 256<<10)
	if e != nil {
		d.Close()
		return nil, e
	}
	var data setupCheckpoint
	if control.DecodeSetupJSON(raw, &data) != nil || !data.Report.Matches(data.Plan) || data.Plan.NodeID != domain.ID(cfg.Control.NodeID) {
		d.Close()
		return nil, errSetupLocal
	}
	return &setupOutbox{dir: d, data: data}, nil
}
func (o *setupOutbox) PendingSetup(context.Context) (*control.SetupReport, error) {
	o.mu.Lock()
	defer o.mu.Unlock()
	if o.data.Receipt != nil {
		return nil, nil
	}
	raw, _ := json.Marshal(o.data.Report)
	var r control.SetupReport
	if control.DecodeSetupJSON(raw, &r) != nil {
		return nil, errSetupLocal
	}
	return &r, nil
}
func (o *setupOutbox) AcknowledgeSetup(_ context.Context, r control.SetupReceipt) error {
	o.mu.Lock()
	defer o.mu.Unlock()
	if o.data.Receipt != nil || r.Contract != control.SetupContract || r.Plan != o.data.Plan.Plan || r.Report != o.data.Report.Report || (r.State != "accepted" && r.State != "rejected") {
		return errSetupLocal
	}
	next := o.data
	next.Receipt = &r
	raw, _ := json.Marshal(next)
	if _, e := o.dir.Replace("outbox.json", raw); e != nil {
		return e
	}
	o.data = next
	return nil
}
func loadSetupMaterial(cfg config.Agent, d *checkpoint.PrivateDir) (setupMaterial, error) {
	var m setupMaterial
	raw, e := d.Read("material.json", 4096)
	defer clear(raw)
	if errors.Is(e, os.ErrNotExist) {
		for _, name := range []string{"outbox.json", "runtime-init"} {
			if _, err := d.Read(name, 256<<10); !errors.Is(err, os.ErrNotExist) {
				return m, errSetupLocal
			}
		}
		if _, err := os.Lstat(filepath.Join(cfg.StateDir, "runtime")); !errors.Is(err, os.ErrNotExist) {
			return m, errSetupLocal
		}
		key, e := ecdh.X25519().GenerateKey(rand.Reader)
		if e != nil {
			return m, e
		}
		short := make([]byte, 8)
		if _, e = rand.Read(short); e != nil {
			return m, e
		}
		secret := key.Bytes()
		defer clear(secret)
		m = setupMaterial{NodeID: domain.ID(cfg.Control.NodeID), Reality: control.SetupReality{Material: cfg.Runtime.Setup.Material, Pubkey: base64.RawURLEncoding.EncodeToString(key.PublicKey().Bytes()), ShortIDs: []string{hex.EncodeToString(short)}}, Private: base64.RawURLEncoding.EncodeToString(secret)}
		raw, e = json.Marshal(m)
		defer clear(raw)
		if e != nil {
			return m, e
		}
		if _, e = d.Replace("material.json", raw); e != nil {
			return m, e
		}
	} else if e != nil {
		return m, e
	} else if control.DecodeSetupJSON(raw, &m) != nil {
		return m, errSetupLocal
	}
	if m.NodeID != domain.ID(cfg.Control.NodeID) || m.Reality.Material != cfg.Runtime.Setup.Material || len(m.Reality.ShortIDs) != 1 {
		return m, errSetupLocal
	}
	secret, e := base64.RawURLEncoding.Strict().DecodeString(m.Private)
	defer clear(secret)
	if e != nil {
		return m, errSetupLocal
	}
	key, e := ecdh.X25519().NewPrivateKey(secret)
	if e != nil || base64.RawURLEncoding.EncodeToString(key.PublicKey().Bytes()) != m.Reality.Pubkey {
		return m, errSetupLocal
	}
	short, e := hex.DecodeString(m.Reality.ShortIDs[0])
	if e != nil || len(short) != 8 {
		return m, errSetupLocal
	}
	return m, nil
}
func setupConfig(ctx context.Context, cfg config.Agent, p control.SetupPlan, reality control.SetupReality, checkPorts bool) (config.Agent, error) {
	if cfg.Control == nil || cfg.Control.Mode != "runtime" || cfg.Runtime == nil || !cfg.Runtime.EnableV2 || cfg.Runtime.Setup == nil || cfg.Runtime.Provisioning == nil || p.NodeID != domain.ID(cfg.Control.NodeID) || !p.Valid() || !reflect.DeepEqual(p.Choices, cfg.Runtime.Setup.Choices) || reality.Material != cfg.Runtime.Setup.Material {
		return cfg, errSetupPolicy
	}
	advertise, ae := netip.ParseAddr(p.Choices.AdvertiseHost)
	if ae != nil || !advertise.Is4() {
		return cfg, errors.New("SETUP_UNSUPPORTED")
	}
	local := cfg.Runtime.Provisioning
	if local.Topology.ProtectedEndpoints == nil || len(local.Topology.ProtectedEndpoints) == 0 || local.Topology.ProtectedNetworks == nil || local.Topology.ProtectedInterfaces == nil || !slices.Contains(local.Topology.ProtectedNetworks, netip.MustParsePrefix("198.18.0.0/16")) {
		return cfg, errSetupPolicy
	}
	u, e := url.Parse(cfg.Control.ControllerURL)
	if e != nil {
		return cfg, errSetupPolicy
	}
	port := uint16(443)
	if u.Port() != "" {
		n, e := net.LookupPort("tcp", u.Port())
		if e != nil {
			return cfg, errSetupPolicy
		}
		port = uint16(n)
	}
	addresses, e := net.DefaultResolver.LookupNetIP(ctx, "ip", u.Hostname())
	if e != nil || len(addresses) == 0 {
		return cfg, errSetupPolicy
	}
	for _, addr := range addresses {
		if !slices.Contains(local.Topology.ProtectedEndpoints, netip.AddrPortFrom(addr.Unmap(), port)) {
			return cfg, errSetupPolicy
		}
	}
	probe := netip.AddrPortFrom(netip.MustParseAddr(p.Choices.Canary.Host), p.Choices.Canary.Port)
	if !slices.Contains(local.EgressProbes, probe) {
		return cfg, errSetupPolicy
	}
	loops, e := execution.ObserveLoopInventory(ctx, local.Topology.Inventory())
	if e != nil {
		return cfg, e
	}
	// Apply the same protected topology guard used by runtime observation.
	canary := control.EgressTarget{NodeID: p.NodeID, Type: "http", Host: p.Choices.Canary.Host, DialIP: p.Choices.Canary.Host, Port: p.Choices.Canary.Port}
	if control.CheckEgressTargetLoops(canary, loops, nil) != nil {
		return cfg, errSetupPolicy
	}
	if checkPorts {
		// Reject protected and currently occupied listener ports; no claim of reservation.
		first, last := p.Choices.PoolFirst, p.Choices.PoolLast
		if p.Choices.RequestedPort != 0 {
			first, last = p.Choices.RequestedPort, p.Choices.RequestedPort
		}
		for port := int(first); port <= int(last); port++ {
			if setupListenProtected(loops, netip.MustParseAddr(p.Choices.ListenAddress), uint16(port)) {
				return cfg, errSetupPolicy
			}
			ln, err := net.Listen("tcp4", net.JoinHostPort(p.Choices.ListenAddress, strconv.Itoa(port)))
			if err != nil {
				return cfg, errSetupPolicy
			}
			ln.Close()
		}
	}
	dest, err := netip.ParseAddrPort(p.Choices.RealityDestination)
	if err != nil {
		return cfg, errSetupPolicy
	}
	target := control.EgressTarget{NodeID: p.NodeID, Type: "http", Host: dest.Addr().String(), DialIP: dest.Addr().String(), Port: dest.Port()}
	if control.CheckEgressTargetLoops(target, loops, nil) != nil {
		return cfg, errSetupPolicy
	}
	dns, socks, _, e := control.SetupCandidate(p, reality)
	if e != nil {
		return cfg, e
	}
	if len(local.Sockets) > 0 && !reflect.DeepEqual(local.Sockets, socks) {
		return cfg, errSetupPolicy
	}
	if local.DNS.Pin.Valid() && !reflect.DeepEqual(local.DNS, dns) {
		return cfg, errSetupPolicy
	}
	// Copy; keep every approved target, topology address, interface, and probe.
	r := *cfg.Runtime
	provisioning := *local
	provisioning.DNS = dns
	provisioning.Sockets = socks
	// Runtime probes consume the first entry; retain the entire approved set,
	// with exactly the plan-selected numeric canary first.
	provisioning.EgressProbes = setupCanaries(local.EgressProbes, probe)
	r.Provisioning = &provisioning
	r.Materials = append([]control.LocalMaterial{}, cfg.Runtime.Materials...)
	if !slices.Contains(r.Materials, reality.Material) {
		r.Materials = append(r.Materials, reality.Material)
	}
	cfg.Runtime = &r
	return cfg, nil
}

// Setup uses already trusted local binaries/configuration. Installer/service delivery is Q1-B.
// Its only stdin fields are the typed public plan and optional enrollment credential.
func Setup(ctx context.Context, cfg config.Agent, input io.Reader) (out any, resultErr error) {
	defer func() {
		if resultErr != nil {
			switch resultErr.Error() {
			case "LOCAL_POLICY_DENIED", "SETUP_LOCAL_MISMATCH", "SETUP_PLAN_STALE", "SETUP_UNSUPPORTED":
			default:
				resultErr = errors.New("SETUP_UNAVAILABLE")
			}
		}
	}()
	raw, e := io.ReadAll(io.LimitReader(input, (256<<10)+1))
	defer clear(raw)
	var in setupInput
	if e != nil || len(raw) > 256<<10 || control.DecodeSetupJSON(raw, &in) != nil || in.Contract != control.SetupContract || !in.Plan.Valid() {
		return nil, errSetupLocal
	}
	if !in.Plan.ExpiresAt.After(time.Now()) {
		return nil, errors.New("SETUP_PLAN_STALE")
	}
	if cfg.Runtime == nil || cfg.Runtime.Setup == nil || cfg.Control == nil {
		return nil, errors.New("SETUP_UNSUPPORTED")
	}
	if e = localstate.Prepare(cfg.StateDir); e != nil {
		return nil, e
	}
	// Enrollment and local key generation are protected by the normal lifecycle lock.
	unlock, e := localstate.Lock(cfg.StateDir)
	if e != nil {
		return nil, e
	}
	d, e := setupDir(cfg)
	if e != nil {
		unlock()
		return nil, e
	}
	m, e := loadSetupMaterial(cfg, d)
	if e == nil {
		cfg, e = setupConfig(ctx, cfg, in.Plan, m.Reality, true)
	}
	if e == nil {
		if _, err := os.Lstat(filepath.Join(cfg.StateDir, "runtime")); errors.Is(err, os.ErrNotExist) {
			_, e = channel.OpenSetupControlOnly(cfg.StateDir, domain.ID(cfg.Control.NodeID))
		} else if err != nil {
			e = err
		}
	}
	if e == nil {
		identity, client, err := openEnrollment(cfg)
		e = err
		if e == nil {
			if _, err = identity.Certificate(time.Now()); err != nil {
				e = client.Enroll(ctx, in.EnrollmentToken)
			}
		}
	}
	d.Close()
	unlock()
	if e != nil {
		return nil, e
	}
	in.EnrollmentToken = ""
	marker := filepath.Join(cfg.StateDir, runtimeModeFile)
	if _, e = os.Lstat(marker); errors.Is(e, os.ErrNotExist) {
		if e = PrepareRuntime(ctx, cfg, nil); e != nil {
			return nil, e
		}
	} else if e != nil {
		return nil, e
	}
	// The existing immutable import service enforces the reference and file policy.
	materialRaw, _ := json.Marshal(struct {
		Materials []struct {
			Ref  control.LocalMaterial `json:"ref"`
			Data []byte                `json:"data"`
		} `json:"materials"`
	}{Materials: []struct {
		Ref  control.LocalMaterial `json:"ref"`
		Data []byte                `json:"data"`
	}{{Ref: m.Reality.Material, Data: []byte(m.Private)}}})
	defer clear(materialRaw)
	if e = ImportMaterials(ctx, cfg, bytes.NewReader(materialRaw)); e != nil {
		return nil, e
	}
	m.Private = ""
	unlock, e = localstate.Lock(cfg.StateDir)
	if e != nil {
		return nil, e
	}
	d, e = setupDir(cfg)
	if e != nil {
		unlock()
		return nil, e
	}
	var old setupCheckpoint
	prior, pe := d.Read("outbox.json", 256<<10)
	if pe == nil {
		if control.DecodeSetupJSON(prior, &old) != nil || !old.Report.Matches(old.Plan) {
			d.Close()
			unlock()
			return nil, errSetupLocal
		}
	} else if !errors.Is(pe, os.ErrNotExist) {
		d.Close()
		unlock()
		return nil, pe
	}
	if pe != nil || old.Plan.Plan != in.Plan.Plan {
		dns, socks, ep, err := control.SetupCandidate(in.Plan, m.Reality)
		if err != nil {
			d.Close()
			unlock()
			return nil, err
		}
		key, err := domain.NewID("report")
		if err != nil {
			d.Close()
			unlock()
			return nil, err
		}
		topology, _ := control.ComponentDigest(cfg.Runtime.Provisioning.Topology)
		report := control.SetupReport{Contract: control.SetupContract, Plan: in.Plan.Plan, Report: control.Pin{ID: key, Revision: 1}, NodeRevision: in.Plan.NodeRevision, ApprovedChoicesDigest: in.Plan.Plan.Digest, Reality: m.Reality, EndpointPublic: ep, ApprovedDNS: dns, ApprovedSockets: socks, TopologyDigest: topology, Canary: in.Plan.Choices.Canary, CreatedAt: time.Now().UTC()}
		report.Report.Digest, _ = report.Digest()
		old = setupCheckpoint{Plan: in.Plan, Report: report}
		b, _ := json.Marshal(old)
		_, e = d.Replace("outbox.json", b)
	} else if topology, _ := control.ComponentDigest(cfg.Runtime.Provisioning.Topology); !reflect.DeepEqual(old.Plan, in.Plan) || !reflect.DeepEqual(old.Report.Reality, m.Reality) || topology != old.Report.TopologyDigest {
		e = errSetupLocal
	}
	d.Close()
	unlock()
	if e != nil {
		return nil, e
	}
	if old.Receipt != nil {
		if old.Receipt.State == "accepted" {
			return old.Receipt, nil
		}
		return nil, errors.New(old.Receipt.Code)
	}
	// Run the ordinary authenticated runtime while awaiting the durable exact receipt.
	runCtx, cancel := context.WithTimeout(ctx, 45*time.Second)
	defer cancel()
	done := make(chan error, 1)
	go func() { done <- Run(runCtx, cfg, slog.New(slog.NewTextHandler(io.Discard, nil))) }()
	tick := time.NewTicker(100 * time.Millisecond)
	defer tick.Stop()
	for {
		select {
		case err := <-done:
			if err != nil {
				return nil, err
			}
			return nil, errors.New("SETUP_UNAVAILABLE")
		case <-runCtx.Done():
			cancel()
			<-done
			return nil, errors.New("SETUP_UNAVAILABLE")
		case <-tick.C:
			box, err := openSetupOutbox(cfg)
			if err != nil {
				continue
			}
			receipt := box.data.Receipt
			box.dir.Close()
			if receipt != nil {
				cancel()
				<-done
				if receipt.State != "accepted" {
					return nil, errors.New(receipt.Code)
				}
				return receipt, nil
			}
		}
	}
}

// The node's approved socket, DNS and next-node allowlist also constrain actual
// runtime artifacts, including ordinary recovery. No policy is learned remotely.
func validateSetupBundle(cfg config.Agent, b control.BundleV2) error {
	p := cfg.Runtime.Provisioning
	if b.NodeID != domain.ID(cfg.Control.NodeID) || !reflect.DeepEqual(b.DNS, p.DNS) {
		return errSetupPolicy
	}
	for _, l := range b.Listeners {
		socket := l.Socket
		spec := control.SocketSpec{TLSLeafSHA256: socket.TLSLeafSHA256, Address: socket.Address, RequestedPort: socket.ConfigPort, Transport: socket.Transport, Certificate: socket.Certificate, PrivateKey: socket.PrivateKey, RealityKey: socket.RealityKey, RealityDestination: socket.RealityDestination, ServerNames: socket.ServerNames, ShortIDs: socket.ShortIDs}
		if len(l.Tail.Hops) < 1 || l.Tail.Hops[0].Endpoint.Protocol != domain.VLESS || l.Tail.Hops[0].NodeConfig != p.Sockets[0].Pin || !reflect.DeepEqual(spec, p.Sockets[0].Spec) || socket.Port < p.Sockets[0].PoolFirst || socket.Port > p.Sockets[0].PoolLast {
			return errSetupPolicy
		}
		if len(l.Tail.Hops) > 1 && !slices.Contains(cfg.Runtime.Setup.Choices.AllowedNextNodes, l.Tail.Hops[1].NodeID) {
			return errSetupPolicy
		}
	}
	return nil
}

// A typed, durable initialization intent allows interrupted setup to fill only
// missing runtime files. Existing keys/checkpoints/markers are validated and reused.
// The caller holds the ordinary component lock and has checked its mTLS identity.
func prepareSetupRuntimeLocked(ctx context.Context, cfg config.Agent, node domain.ID) error {
	d, e := setupDir(cfg)
	if e != nil {
		return e
	}
	defer d.Close()
	intent, e := d.Read("runtime-init", 128)
	runtimeDir := filepath.Join(cfg.StateDir, "runtime")
	if errors.Is(e, os.ErrNotExist) {
		if _, err := os.Lstat(runtimeDir); !errors.Is(err, os.ErrNotExist) {
			return errSetupLocal
		}
		if _, e = d.Replace("runtime-init", []byte(node)); e != nil {
			return e
		}
	} else if e != nil || string(intent) != string(node) {
		return errSetupLocal
	}
	for _, path := range []string{runtimeDir, filepath.Join(runtimeDir, "checkpoint"), filepath.Join(runtimeDir, "process"), filepath.Join(runtimeDir, "api"), filepath.Join(runtimeDir, "config"), filepath.Join(runtimeDir, "config/materials"), filepath.Join(runtimeDir, "probes")} {
		if e = os.Mkdir(path, 0700); e != nil && !errors.Is(e, os.ErrExist) {
			return e
		}
		dir, e := checkpoint.OpenPrivateDir(path)
		if e != nil {
			return e
		}
		e = dir.Sync()
		dir.Close()
		if e != nil {
			return e
		}
		parent, e := checkpoint.OpenPrivateDir(filepath.Dir(path))
		if e != nil {
			return e
		}
		e = parent.Sync()
		parent.Close()
		if e != nil {
			return e
		}
	}
	root, e := checkpoint.OpenPrivateDir(runtimeDir)
	if e != nil {
		return e
	}
	defer root.Close()
	key, e := root.Read("checkpoint.key", 32)
	defer clear(key)
	if errors.Is(e, os.ErrNotExist) {
		entries, err := os.ReadDir(filepath.Join(runtimeDir, "checkpoint"))
		if err != nil || len(entries) != 0 {
			return errSetupLocal
		}
		key = make([]byte, 32)
		if _, e = rand.Read(key); e != nil {
			return e
		}
		if _, e = root.Replace("checkpoint.key", key); e != nil {
			return e
		}
	} else if e != nil || len(key) != 32 {
		return errSetupLocal
	}
	defer clear(key)
	api, e := root.Read("api.key", 32)
	defer clear(api)
	if errors.Is(e, os.ErrNotExist) {
		api = make([]byte, 32)
		if _, e = rand.Read(api); e != nil {
			return e
		}
		if _, e = root.Replace("api.key", api); e != nil {
			return e
		}
	} else if e != nil || len(api) != 32 {
		return errSetupLocal
	}
	defer clear(api)
	if _, e = runtimeProcess(cfg); e != nil {
		return e
	}
	store, e := checkpoint.Open(checkpoint.Options{Dir: filepath.Join(runtimeDir, "checkpoint"), NodeID: node, KeyID: "runtime-v1", Key: key})
	if e != nil {
		return e
	}
	if e = store.Close(); e != nil {
		return e
	}
	if b, err := root.Read("prepared", 128); err == nil {
		if string(b) != string(node) {
			return errSetupLocal
		}
	} else if errors.Is(err, os.ErrNotExist) {
		if _, e = root.Replace("prepared", []byte(node)); e != nil {
			return e
		}
	} else {
		return err
	}
	state, e := checkpoint.OpenPrivateDir(cfg.StateDir)
	if e != nil {
		return e
	}
	defer state.Close()
	if b, err := state.Read(runtimeModeFile, 128); err == nil {
		if string(b) != string(node) {
			return errSetupLocal
		}
		return nil
	} else if !errors.Is(err, os.ErrNotExist) {
		return err
	}
	if ctx.Err() != nil {
		return ctx.Err()
	}
	_, e = state.Replace(runtimeModeFile, []byte(node))
	return e
}

// A remote control endpoint may legitimately use the same number as this node's
// listener. Protect overlapping local bindings, while retaining every endpoint
// in the independent egress/REALITY loop checks.
func setupListenProtected(loops control.LoopInventory, listen netip.Addr, port uint16) bool {
	for _, ep := range loops.ProtectedEndpoints {
		if ep.Port() != port {
			continue
		}
		ip := ep.Addr().Unmap()
		if ip.IsUnspecified() {
			return true
		}
		local := ip.IsLoopback() || slices.Contains(loops.LocalAddresses, ip)
		if ip.Is4() && (listen == ip || listen.IsUnspecified() && local) {
			return true
		}
	}
	return false
}

func setupCanaries(approved []netip.AddrPort, selected netip.AddrPort) []netip.AddrPort {
	index := slices.Index(approved, selected)
	if index < 0 {
		return nil
	}
	out := make([]netip.AddrPort, 0, len(approved))
	out = append(out, selected)
	out = append(out, approved[:index]...)
	return append(out, approved[index+1:]...)
}
