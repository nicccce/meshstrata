package controller

import (
	"context"
	"io"
	"net"
	"net/http"
	"net/netip"
	"net/url"
	"slices"
	"strings"
	"time"

	"github.com/nicccce/meshstrata/internal/config"
	"github.com/nicccce/meshstrata/internal/control"
	"github.com/nicccce/meshstrata/internal/httpx"
)

type setupLookup func(context.Context, string) []string

func setupAddresses(ctx context.Context, name string) []string {
	ctx, cancel := context.WithTimeout(ctx, 2*time.Second)
	defer cancel()
	// Resolve only the supplied absolute DNS name, without search suffixes.
	ips, err := net.DefaultResolver.LookupNetIP(ctx, "ip4", name+".")
	if err != nil {
		return nil
	}
	var addresses []string
	for _, ip := range ips {
		ip = ip.Unmap()
		if ip.Is4() && ip.IsGlobalUnicast() && !slices.Contains(addresses, ip.String()) {
			addresses = append(addresses, ip.String())
			if len(addresses) == 8 {
				break
			}
		}
	}
	return addresses
}

func validSetupName(name string) bool {
	return control.DomainName(name) && strings.Contains(name, ".") && strings.Trim(name, "0123456789.") != ""
}

func resolveSetupHandler(lookup setupLookup) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		var in struct {
			Name string `json:"name"`
		}
		raw, err := io.ReadAll(http.MaxBytesReader(w, r.Body, 1024))
		if err != nil || r.URL.RawQuery != "" || r.URL.ForceQuery || r.Header.Get("Content-Type") != "application/json" || control.DecodeSetupJSON(raw, &in) != nil {
			httpx.Error(w, 400, "INVALID_ARGUMENT")
			return
		}
		name := strings.ToLower(in.Name)
		if !validSetupName(name) {
			httpx.Error(w, 400, "INVALID_ARGUMENT")
			return
		}
		addresses := lookup(r.Context(), name)
		if len(addresses) == 0 {
			httpx.Error(w, 404, "NOT_FOUND")
			return
		}
		httpx.JSON(w, 200, map[string]any{"addresses": addresses})
	})
}

type realityDefaults struct {
	Destination string `json:"destination"`
	ServerName  string `json:"server_name"`
}

type setupDefaults struct {
	Canaries    []control.SetupCanary `json:"canaries"`
	Builtin     bool                  `json:"builtin,omitempty"`
	Reality     *realityDefaults      `json:"reality,omitempty"`
	APIEndpoint string                `json:"api_endpoint,omitempty"`
}

// The browser never supplies the public origin. Only the dedicated setup listener
// can be suggested as a TLS target. Web and mTLS endpoints stay protected.
func setupDefaultsHandler(cfg config.ControllerSecure, lookup setupLookup) http.Handler {
	out := setupDefaults{Canaries: make([]control.SetupCanary, 0, len(cfg.EgressProbes))}
	for _, probe := range cfg.EgressProbes {
		ip := probe.Addr()
		if !probe.IsValid() || ip.Zone() != "" || ip.Is4In6() || ip.IsUnspecified() || ip.IsMulticast() || probe.Port() == 0 {
			continue
		}
		out.Canaries = append(out.Canaries, control.SetupCanary{Host: ip.String(), Port: probe.Port()})
	}
	var host, port string
	if u, err := url.Parse(cfg.PublicOrigin); err == nil && u.Scheme == "https" {
		host, port = strings.ToLower(u.Hostname()), u.Port()
		if port == "" {
			port = "443"
		}
	}
	if cfg.SetupListenAddress != "" && len(cfg.EgressProbes) > 0 {
		out.Builtin = true
		if validSetupName(host) && cfg.EgressProbes[0].Addr().Is4() {
			out.Reality = &realityDefaults{Destination: cfg.EgressProbes[0].String(), ServerName: host}
		}
	}
	if ip, err := netip.ParseAddr(host); err == nil && ip.Is4() {
		out.APIEndpoint = net.JoinHostPort(host, port)
	} else if ctrl, err := url.Parse(cfg.ControllerURL); err == nil && out.Builtin && validSetupName(host) && strings.EqualFold(ctrl.Hostname(), host) {
		// Same-host deployments pin the address selected at installation, even
		// before the public DNS record is visible from the Controller.
		out.APIEndpoint = net.JoinHostPort(cfg.EgressProbes[0].Addr().String(), port)
	}
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.RawQuery != "" || r.URL.ForceQuery {
			httpx.Error(w, 400, "INVALID_ARGUMENT")
			return
		}
		response := out
		if response.APIEndpoint == "" && validSetupName(host) {
			if ips := lookup(r.Context(), host); len(ips) == 1 {
				response.APIEndpoint = net.JoinHostPort(ips[0], port)
			}
		}
		httpx.JSON(w, 200, response)
	})
}
