package config

import (
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"log/slog"
	"net"
	"net/netip"
	"net/url"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"time"

	"github.com/nicccce/meshstrata/internal/control"
	"github.com/nicccce/meshstrata/internal/domain"
	"github.com/nicccce/meshstrata/internal/logging"
	"github.com/nicccce/meshstrata/internal/privatefile"
)

type Common struct {
	StateDir            string `json:"state_dir"`
	LogLevel            string `json:"log_level"`
	LogFileBytes        int64  `json:"log_file_bytes,omitempty"`
	LogFiles            int    `json:"log_files,omitempty"`
	LogTotalBytes       int64  `json:"log_total_bytes,omitempty"`
	LogRetentionSeconds int64  `json:"log_retention_seconds,omitempty"`
}

type Controller struct {
	Common
	ListenAddress string            `json:"listen_address"`
	Secure        *ControllerSecure `json:"secure,omitempty"`
}

type Agent struct {
	Common
	Control *AgentControl `json:"control,omitempty"`
	Runtime *AgentRuntime `json:"runtime,omitempty"`
}
type ControllerSecure struct {
	ScriptRuntime        string            `json:"script_runtime,omitempty"`
	ScriptNetwork        bool              `json:"script_network,omitempty"`
	EnableV2             bool              `json:"enable_v2,omitempty"`
	PublicOrigin         string            `json:"public_origin,omitempty"`
	EgressProbes         []netip.AddrPort  `json:"egress_probes,omitempty"`
	TLSCertFile          string            `json:"tls_cert_file"`
	TLSKeyFile           string            `json:"tls_key_file"`
	WebCAFile            string            `json:"web_ca_file"`
	AllowedOrigins       []string          `json:"allowed_origins"`
	CurrentKeyID         string            `json:"current_key_id"`
	KeyFiles             map[string]string `json:"key_files"`
	BootstrapFile        string            `json:"bootstrap_file,omitempty"`
	BootstrapLoopback    bool              `json:"bootstrap_loopback,omitempty"`
	ControlListenAddress string            `json:"control_listen_address"`
	SetupListenAddress   string            `json:"setup_listen_address,omitempty"`
	EnableUDPProbe       bool              `json:"enable_udp_probe,omitempty"`
	ControllerURL        string            `json:"controller_url"`
	ServerNames          []string          `json:"server_names"`
}

// Provisioning is trusted local policy, separate from administrative requests.
type Provisioning struct {
	DNS          control.DNSInput             `json:"dns"`
	Sockets      []control.PinnedSocketSpecV2 `json:"sockets"`
	Topology     ProtectedTopology            `json:"topology"`
	EgressProbes []netip.AddrPort             `json:"egress_probes"`
	Targets      []ProvisionedTarget          `json:"targets,omitempty"`
}
type ProtectedTopology struct {
	LocalAddresses      []netip.Addr     `json:"local_addresses"`
	ProtectedEndpoints  []netip.AddrPort `json:"protected_endpoints"`
	ProtectedNetworks   []netip.Prefix   `json:"protected_networks"`
	ProtectedInterfaces []string         `json:"protected_interfaces"`
}

func (p ProtectedTopology) Inventory() control.LoopInventory {
	return control.LoopInventory{LocalAddresses: p.LocalAddresses, ProtectedEndpoints: p.ProtectedEndpoints, ProtectedNetworks: p.ProtectedNetworks, ProtectedInterfaces: p.ProtectedInterfaces}
}

type ProvisionedTarget struct {
	Pin  control.Pin          `json:"pin"`
	Spec control.EgressTarget `json:"spec"`
	Auth *control.EgressAuth  `json:"auth,omitempty"`
}
type SetupPolicy struct {
	Choices  control.SetupChoices  `json:"choices"`
	Material control.LocalMaterial `json:"material"`
}

type AgentRuntime struct {
	Setup        *SetupPolicy            `json:"setup,omitempty"`
	EnableV2     bool                    `json:"enable_v2,omitempty"`
	Provisioning *Provisioning           `json:"provisioning,omitempty"`
	MihomoBinary string                  `json:"mihomo_binary"`
	Materials    []control.LocalMaterial `json:"materials,omitempty"`
}

type AgentControl struct {
	Mode          string `json:"mode"`
	ControllerURL string `json:"controller_url"`
	CAFile        string `json:"ca_file"`
	CAFingerprint string `json:"ca_fingerprint,omitempty"`
	NodeID        string `json:"node_id"`
	TokenFile     string `json:"token_file,omitempty"`
}

func (cfg Common) LoggingLevel() string    { return cfg.LogLevel }
func (cfg Common) LoggingStateDir() string { return cfg.StateDir }
func (cfg Common) LoggingPolicy() logging.Policy {
	p := logging.DefaultPolicy()
	if cfg.LogFileBytes != 0 {
		p.FileBytes = cfg.LogFileBytes
	}
	if cfg.LogFiles != 0 {
		p.Files = cfg.LogFiles
	}
	if cfg.LogTotalBytes != 0 {
		p.TotalBytes = cfg.LogTotalBytes
	}
	if cfg.LogRetentionSeconds != 0 {
		p.Retention = time.Duration(cfg.LogRetentionSeconds) * time.Second
	}
	return p
}
func defaultCommon(state string) Common {
	p := logging.DefaultPolicy()
	return Common{StateDir: state, LogLevel: "warn", LogFileBytes: p.FileBytes, LogFiles: p.Files, LogTotalBytes: p.TotalBytes, LogRetentionSeconds: int64(p.Retention / time.Second)}
}

func LoadController(path string) (Controller, error) {
	cfg := Controller{Common: defaultCommon(".local/controller"), ListenAddress: "127.0.0.1:8443"}
	if err := decode(path, &cfg); err != nil {
		return cfg, err
	}
	if err := cfg.Common.validate(); err != nil {
		return cfg, err
	}
	host, port, err := net.SplitHostPort(cfg.ListenAddress)
	if err != nil {
		return cfg, fmt.Errorf("listen_address must be an IP address and port: %w", err)
	}
	ip := net.ParseIP(host)
	if ip == nil || (cfg.Secure == nil && !ip.IsLoopback()) {
		return cfg, errors.New("listen_address must use a loopback IP; this development server does not support public HTTP")
	}
	n, err := strconv.Atoi(port)
	if err != nil || n < 1 || n > 65535 {
		return cfg, errors.New("listen_address port must be between 1 and 65535")
	}
	if cfg.Secure != nil {
		s := cfg.Secure
		if (s.ScriptRuntime != "" && (s.ScriptRuntime != "docker" && s.ScriptRuntime != "podman" || !s.EnableV2)) || (s.ScriptNetwork && s.ScriptRuntime == "") {
			return cfg, errors.New("scripts require V2 and a docker or podman runtime")
		}
		if s.BootstrapLoopback && !ip.IsLoopback() {
			return cfg, errors.New("bootstrap_loopback requires a loopback listen_address")
		}
		if s.TLSCertFile == "" || s.TLSKeyFile == "" || s.CurrentKeyID == "" || len(s.KeyFiles) == 0 || len(s.AllowedOrigins) == 0 || s.ControlListenAddress == "" || s.ControllerURL == "" || len(s.ServerNames) == 0 {
			return cfg, errors.New("secure mode requires complete TLS, keyring, origin and control configuration")
		}
		if s.EnableV2 && s.PublicOrigin == "" {
			return cfg, errors.New("V2 requires trusted public_origin")
		}
		if len(s.EgressProbes) > 8 || s.EnableV2 && len(s.EgressProbes) == 0 {
			return cfg, errors.New("V2 requires 1-8 numeric egress probes")
		}
		for _, p := range s.EgressProbes {
			if !p.IsValid() || p.Port() == 0 || p.Addr().IsUnspecified() || p.Addr().IsMulticast() {
				return cfg, errors.New("invalid numeric canary")
			}
		}
		_, controlPort, err := net.SplitHostPort(s.ControlListenAddress)
		if err != nil {
			return cfg, errors.New("invalid control_listen_address")
		}
		if s.EnableUDPProbe && s.SetupListenAddress == "" {
			return cfg, errors.New("enable_udp_probe requires the built-in setup listener")
		}
		if s.SetupListenAddress != "" {
			addr, err := netip.ParseAddrPort(s.SetupListenAddress)
			if !s.EnableV2 || err != nil || !addr.Addr().Is4() || addr.Addr().IsMulticast() || addr.Port() == 0 {
				return cfg, errors.New("setup_listen_address requires V2 and an IPv4 listen address with port 1-65535")
			}
			if probe := s.EgressProbes[0]; !probe.Addr().Is4() || probe.Port() != addr.Port() {
				return cfg, errors.New("first egress probe must use IPv4 and the setup listener port")
			}
			port := int(addr.Port())
			nodePort, err := strconv.Atoi(controlPort)
			if err != nil || port == n || port == nodePort {
				return cfg, errors.New("setup listener requires a separate port from the web and node control listeners")
			}
			for _, origin := range []string{s.PublicOrigin, s.ControllerURL} {
				u, err := url.Parse(origin)
				if err != nil {
					return cfg, errors.New("invalid public origin or controller URL")
				}
				publicPort, _ := strconv.Atoi(u.Port())
				if publicPort == port || u.Port() == "" && port == 443 {
					return cfg, errors.New("setup listener requires a separate port from public HTTPS and node control")
				}
			}
		}
	}
	return cfg, nil
}

func LoadAgent(path string) (Agent, error) {
	cfg := Agent{Common: defaultCommon(".local/agent")}
	if err := decode(path, &cfg); err != nil {
		return cfg, err
	}
	if err := cfg.Common.validate(); err != nil {
		return cfg, err
	}
	if cfg.Control != nil {
		c := cfg.Control
		if c.Mode == "" {
			c.Mode = "control_only"
		}
		if (c.Mode != "control_only" && c.Mode != "runtime") ||
			c.ControllerURL == "" || c.CAFile == "" || !domain.ID(c.NodeID).Valid() {
			return cfg, errors.New("control requires mode control_only or runtime, controller_url, ca_file and valid node_id")
		}
	}
	runtimeEnabled := cfg.Control != nil && cfg.Control.Mode == "runtime"
	if runtimeEnabled != (cfg.Runtime != nil) {
		return cfg, errors.New("runtime configuration requires explicit runtime mode")
	}
	if runtimeEnabled && (!filepath.IsAbs(cfg.Runtime.MihomoBinary) ||
		filepath.Clean(cfg.Runtime.MihomoBinary) != cfg.Runtime.MihomoBinary || len(cfg.RuntimeSocketPath()) > 100) {
		return cfg, errors.New("runtime requires an absolute Mihomo path and a short state_dir")
	}
	if cfg.Runtime != nil && cfg.Runtime.EnableV2 {
		p := cfg.Runtime.Provisioning
		if p == nil || (cfg.Runtime.Setup == nil && (len(p.Sockets) < 1 || !p.DNS.Pin.Valid())) || len(p.Sockets) > 32 || len(p.Topology.ProtectedEndpoints) == 0 || p.Topology.ProtectedNetworks == nil || p.Topology.ProtectedInterfaces == nil || len(p.EgressProbes) < 1 || len(p.EgressProbes) > 8 || len(p.Targets) > control.MaxEgressTargets {
			return cfg, errors.New("V2 requires bounded local provisioning and explicit protection topology")
		}
		for _, probe := range p.EgressProbes {
			if !probe.IsValid() || probe.Port() == 0 || probe.Addr().IsUnspecified() || probe.Addr().IsMulticast() {
				return cfg, errors.New("invalid numeric canary")
			}
		}
	}
	if cfg.Runtime != nil && cfg.Runtime.Setup != nil {
		p := cfg.Runtime.Setup
		if !cfg.Runtime.EnableV2 || !p.Choices.Valid() || !p.Material.ID.Valid() || p.Material.Purpose != "reality_private_key" {
			return cfg, errors.New("invalid setup policy")
		}
	}
	if cfg.Runtime != nil && cfg.Runtime.Provisioning != nil {
		for _, target := range cfg.Runtime.Provisioning.Targets {
			if target.Auth != nil {
				absolute, err := filepath.Abs(path)
				if err != nil {
					return cfg, errors.New("private provisioning file unavailable")
				}
				raw, err := privatefile.Read(absolute, 1<<20)
				clear(raw)
				if err != nil {
					return cfg, errors.New("proxy authentication requires a private provisioning file")
				}
				break
			}
		}
	}
	// Leave enough room for the Unix socket path on Linux (108 bytes including NUL).
	if len(cfg.SocketPath()) > 107 {
		return cfg, errors.New("state_dir is too long for the Agent health socket")
	}
	return cfg, nil
}

func (cfg Agent) RuntimeSocketPath() string {
	return filepath.Join(cfg.StateDir, "runtime", "api", "m.sock")
}

func (cfg Agent) SocketPath() string {
	return filepath.Join(cfg.StateDir, "health.sock")
}

func (cfg *Common) validate() error {
	if strings.TrimSpace(cfg.StateDir) == "" {
		return errors.New("state_dir must not be empty")
	}
	abs, err := filepath.Abs(cfg.StateDir)
	if err != nil {
		return fmt.Errorf("resolve state_dir: %w", err)
	}
	cfg.StateDir = abs
	if cfg.LogFileBytes <= 0 || cfg.LogFiles <= 0 || cfg.LogTotalBytes <= 0 || cfg.LogRetentionSeconds <= 0 || cfg.LogRetentionSeconds > int64(3650*24*time.Hour/time.Second) {
		return errors.New("invalid local log limits")
	}
	if err := cfg.LoggingPolicy().Validate(); err != nil {
		return err
	}
	var level slog.Level
	if err := level.UnmarshalText([]byte(cfg.LogLevel)); err != nil {
		return fmt.Errorf("invalid log_level: %w", err)
	}
	return nil
}

func decode(path string, dest any) error {
	if path == "" {
		return nil
	}
	f, err := os.Open(path)
	if err != nil {
		return fmt.Errorf("open configuration: %w", err)
	}
	defer f.Close()
	decoder := json.NewDecoder(io.LimitReader(f, 1<<20))
	decoder.DisallowUnknownFields()
	// Decode into a raw object first so null cannot silently retain all defaults.
	var raw json.RawMessage
	if err := decoder.Decode(&raw); err != nil {
		return fmt.Errorf("decode configuration: %w", err)
	}
	if len(raw) == 0 || raw[0] != '{' || !control.UniqueJSON(raw) {
		return errors.New("configuration must be a JSON object")
	}
	strict := json.NewDecoder(strings.NewReader(string(raw)))
	strict.DisallowUnknownFields()
	if err := strict.Decode(dest); err != nil {
		return fmt.Errorf("decode configuration: %w", err)
	}
	if err := decoder.Decode(new(any)); err != io.EOF {
		return errors.New("configuration must contain exactly one JSON object")
	}
	return nil
}
