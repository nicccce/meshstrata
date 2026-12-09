// Package backup validates a private scratch copy using Agent's native identity
// and checkpoint readers. It never imports runtime processes or resets state.
package backup

import (
	"bytes"
	"context"
	"crypto/ecdh"
	"encoding/base64"
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"time"

	"github.com/nicccce/meshstrata/agent/internal/checkpoint"
	"github.com/nicccce/meshstrata/agent/internal/enrollment"
	"github.com/nicccce/meshstrata/internal/config"
	"github.com/nicccce/meshstrata/internal/control"
	"github.com/nicccce/meshstrata/internal/domain"
	core "github.com/nicccce/meshstrata/internal/mihomo"
	"github.com/nicccce/meshstrata/internal/pki"
)

var ErrInvalid = errors.New("BACKUP_NODE_STATE_INVALID")

type Info struct {
	NodeID            string          `json:"node_id"`
	CAFingerprint     string          `json:"ca_fingerprint"`
	CertificateSHA256 string          `json:"certificate_sha256"`
	Revision          domain.Revision `json:"checkpoint_revision"`
	Epoch             domain.Revision `json:"revocation_epoch"`
	Tombstones        int             `json:"tombstones"`
	ClockFloor        time.Time       `json:"clock_floor"`
}

// Validate operates only on a same-UID private scratch copy. Every persistent
// ledger/anchor/artifact is preserved. Open requires an existing checkpoint.
func Validate(ctx context.Context, cfg config.Agent, originalState string) (Info, error) {
	info := Info{}
	policy, e := ReadLogPolicy(cfg.StateDir)
	clear(policy)
	if e != nil {
		return info, ErrInvalid
	}
	if cfg.Control == nil || cfg.Runtime == nil {
		return info, ErrInvalid
	}
	raw, e := os.ReadFile(filepath.Join(cfg.StateDir, "identity/management-identity.json"))
	if e != nil {
		return info, ErrInvalid
	}
	defer clear(raw)
	var id struct {
		KeyDER         []byte    `json:"key_der"`
		CSRPEM         []byte    `json:"csr_pem"`
		CertificatePEM []byte    `json:"certificate_pem"`
		CAPEM          []byte    `json:"ca_pem"`
		NodeID         domain.ID `json:"node_id"`
	}
	if json.Unmarshal(raw, &id) != nil || string(id.NodeID) != cfg.Control.NodeID || len(id.CertificatePEM) == 0 {
		return info, ErrInvalid
	}
	if _, e = enrollment.Open(filepath.Join(cfg.StateDir, "identity")); e != nil {
		return info, ErrInvalid
	}
	ca, e := pki.ParseCertificate(id.CAPEM)
	if e != nil {
		return info, ErrInvalid
	}
	cert, e := pki.ParseCertificate(id.CertificatePEM)
	if e != nil {
		return info, ErrInvalid
	}
	approved, e := os.ReadFile(cfg.Control.CAFile)
	if e != nil || !bytes.Equal(bytes.TrimSpace(approved), bytes.TrimSpace(id.CAPEM)) || cfg.Control.CAFingerprint != "" && pki.Fingerprint(ca) != cfg.Control.CAFingerprint {
		return info, ErrInvalid
	}
	if cfg.Runtime.Setup != nil {
		b, e := os.ReadFile(filepath.Join(cfg.StateDir, "setup/material.json"))
		if e != nil {
			return info, ErrInvalid
		}
		defer clear(b)
		var m struct {
			NodeID  domain.ID            `json:"node_id"`
			Reality control.SetupReality `json:"reality"`
			Private string               `json:"private"`
		}
		if control.DecodeSetupJSON(b, &m) != nil || m.NodeID != id.NodeID || m.Reality.Material != cfg.Runtime.Setup.Material {
			return info, ErrInvalid
		}
		key, e := base64.RawURLEncoding.DecodeString(m.Private)
		if e != nil {
			return info, ErrInvalid
		}
		defer clear(key)
		private, e := ecdh.X25519().NewPrivateKey(key)
		if e != nil || base64.RawURLEncoding.EncodeToString(private.PublicKey().Bytes()) != m.Reality.Pubkey {
			return info, ErrInvalid
		}
		b, e = os.ReadFile(filepath.Join(cfg.StateDir, "runtime/config/materials", string(m.Reality.Material.ID)+"."+m.Reality.Material.Purpose))
		if e != nil || string(b) != m.Private {
			return info, ErrInvalid
		}
		clear(b)
		b, e = os.ReadFile(filepath.Join(cfg.StateDir, "setup/outbox.json"))
		if e != nil {
			return info, ErrInvalid
		}
		var box struct {
			Plan    control.SetupPlan     `json:"plan"`
			Report  control.SetupReport   `json:"report"`
			Receipt *control.SetupReceipt `json:"receipt"`
		}
		if control.DecodeSetupJSON(b, &box) != nil || !box.Report.Matches(box.Plan) || box.Plan.NodeID != id.NodeID || box.Report.Reality.Material != m.Reality.Material || box.Report.Reality.Pubkey != m.Reality.Pubkey {
			return info, ErrInvalid
		}
	}
	for _, name := range []string{"runtime-mode", "runtime/prepared"} {
		b, e := os.ReadFile(filepath.Join(cfg.StateDir, name))
		if e != nil || string(b) != string(id.NodeID) {
			return info, ErrInvalid
		}
	}
	key, e := os.ReadFile(filepath.Join(cfg.StateDir, "runtime/checkpoint.key"))
	if e != nil {
		return info, ErrInvalid
	}
	defer clear(key)
	store, e := checkpoint.Open(checkpoint.Options{Dir: filepath.Join(cfg.StateDir, "runtime/checkpoint"), NodeID: id.NodeID, KeyID: "runtime-v1", Key: key, RequireExisting: true})
	if e != nil {
		return info, ErrInvalid
	}
	defer store.Close()
	state, e := store.Load(ctx)
	if e != nil {
		return info, ErrInvalid
	}
	api, e := os.ReadFile(filepath.Join(cfg.StateDir, "runtime/api.key"))
	if e != nil || len(api) != 32 {
		return info, ErrInvalid
	}
	defer clear(api)
	if !filepath.IsAbs(originalState) || filepath.Clean(originalState) != originalState {
		return info, ErrInvalid
	}
	for _, snapshot := range []*control.Snapshot{state.Checkpoint.Candidate, state.Checkpoint.Applied, state.Checkpoint.Verified, state.Checkpoint.Startup, state.Checkpoint.PreviousGood} {
		if snapshot == nil {
			continue
		}
		data, e := os.ReadFile(filepath.Join(cfg.StateDir, "runtime/config", "effective-"+snapshot.EffectiveDigest+".json"))
		if e != nil || core.Digest(data) != snapshot.EffectiveDigest {
			return info, ErrInvalid
		}
		var rendered core.Config
		if json.Unmarshal(data, &rendered) != nil || rendered.Socket != filepath.Join(originalState, "runtime/api/m.sock") || rendered.Secret != base64.RawURLEncoding.EncodeToString(api) {
			clear(data)
			return info, ErrInvalid
		}
		clear(data)
	}
	info = Info{NodeID: string(id.NodeID), CAFingerprint: pki.Fingerprint(ca), CertificateSHA256: pki.Fingerprint(cert), Revision: state.Revision, Epoch: state.RevocationEpoch, Tombstones: len(state.Tombstones), ClockFloor: state.ClockFloor}
	return info, nil
}
