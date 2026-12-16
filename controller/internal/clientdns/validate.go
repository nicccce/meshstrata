// Package clientdns validates the resolvers used for both review and download.
package clientdns

import (
	"net/netip"
	"net/url"
	"strconv"
	"strings"

	"github.com/nicccce/meshstrata/controller/internal/rules/rulespec"
	"github.com/nicccce/meshstrata/controller/internal/stage3"
)

var fakeIP = netip.MustParsePrefix("198.18.0.0/15")

func ValidIP(ip netip.Addr) bool {
	return ip.Zone() == "" && !ip.Is4In6() && ip.IsGlobalUnicast() && !fakeIP.Contains(ip)
}

func Numeric(s string) bool {
	a, err := netip.ParseAddr(s)
	return err == nil && a.Is4() && a.String() == s && ValidIP(a)
}

func safeToken(s string) bool {
	return s != "" && !strings.ContainsFunc(s, func(c rune) bool {
		return !(c >= '0' && c <= '9' || c >= 'a' && c <= 'z' || c >= 'A' && c <= 'Z' || c == '-' || c == '_' || c == '.')
	})
}

func encrypted(s string, literal bool) bool {
	if len(s) > 192 || (!strings.HasPrefix(s, "https://") && (literal || !strings.HasPrefix(s, "tls://"))) || strings.ContainsAny(s, "?#%\\ \t\r\n") {
		return false
	}
	u, err := url.Parse(s)
	if err != nil || u.User != nil {
		return false
	}
	if !Numeric(u.Hostname()) {
		host, ok := rulespec.CanonicalDomain(u.Hostname())
		if literal || !ok || host != u.Hostname() || !strings.Contains(host, ".") {
			return false
		}
	}
	if u.Scheme == "tls" {
		if u.Path != "" {
			return false
		}
	} else {
		if !strings.HasPrefix(u.Path, "/") {
			return false
		}
		for _, component := range strings.Split(u.Path[1:], "/") {
			if !safeToken(component) || component == "." || component == ".." {
				return false
			}
		}
	}
	if u.Port() == "" {
		return u.Host == u.Hostname()
	}
	n, err := strconv.ParseUint(u.Port(), 10, 16)
	return err == nil && n > 0 && u.Host == u.Hostname()+":"+strconv.FormatUint(n, 10)
}

func validateServers(servers []string, valid func(string) bool) bool {
	if len(servers) == 0 || len(servers) > 8 {
		return false
	}
	seen := map[string]bool{}
	for _, s := range servers {
		if seen[s] || !valid(s) {
			return false
		}
		seen[s] = true
	}
	return true
}

// InvalidField returns the first invalid resolver list, or an empty string.
func InvalidField(in stage3.ClientDNS) string {
	if !validateServers(in.Bootstrap, Numeric) {
		return "bootstrap"
	}
	if !validateServers(in.ProxyServers, func(s string) bool { return Numeric(s) || encrypted(s, true) }) {
		return "proxy_servers"
	}
	valid := func(s string) bool { return encrypted(s, false) }
	if !validateServers(in.Business, valid) {
		return "business"
	}
	if len(in.Direct) > 0 && !validateServers(in.Direct, valid) {
		return "direct"
	}
	return ""
}
