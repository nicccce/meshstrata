package stage3

import (
	"encoding/base64"
	"errors"
	"fmt"

	"github.com/nicccce/meshstrata/internal/control"
	"github.com/nicccce/meshstrata/internal/domain"
)

// GenerateProxySecret creates credentials for both subscription entries and
// internal links. fill must populate the entire slice with secure randomness.
func GenerateProxySecret(ep control.ProxyEndpoint, fill func([]byte) error) (ProxySecret, error) {
	var raw [48]byte
	defer clear(raw[:])
	n := 32
	switch ep.Protocol {
	case domain.TUIC:
		n = 48 // UUID v4 and password use disjoint random bytes.
	case domain.VLESS:
		n = 16
	case domain.SS2022:
		if ep.Cipher == "2022-blake3-aes-128-gcm" {
			n = 16
		}
	case domain.Trojan, domain.Hysteria2, domain.AnyTLS:
	default:
		return ProxySecret{}, errors.New("unsupported proxy protocol")
	}
	key := raw[:n]
	if err := fill(key); err != nil {
		return ProxySecret{}, err
	}
	var secret ProxySecret
	if ep.Protocol == domain.VLESS || ep.Protocol == domain.TUIC {
		key[6] = key[6]&15 | 64
		key[8] = key[8]&63 | 128
		secret.UUID = fmt.Sprintf("%x-%x-%x-%x-%x", key[:4], key[4:6], key[6:8], key[8:10], key[10:16])
		key = key[16:]
	}
	if ep.Protocol == domain.SS2022 {
		secret.Password = base64.StdEncoding.EncodeToString(key)
	} else if len(key) > 0 {
		secret.Password = base64.RawURLEncoding.EncodeToString(key)
	}
	return secret, nil
}
