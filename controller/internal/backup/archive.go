// Package backup supplies cold, authenticated-encrypted recovery bundles only.
// No upgrade, network execution, automatic service control or in-place restore.
package backup

import (
	"archive/tar"
	"bytes"
	"compress/gzip"
	"crypto/aes"
	"crypto/cipher"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"io"
	"sort"
	"time"
)

const contract = "meshstrata.recovery.v1"
const magic = "MSRECOVERY\x00\x01"
const maxArchive = 256 << 20
const maxExpanded = 1 << 30

var timeNow = time.Now

func hash(b []byte) string   { h := sha256.Sum256(b); return hex.EncodeToString(h[:]) }
func jsonBytes(v any) []byte { b, _ := json.MarshalIndent(v, "", "  "); return append(b, '\n') }
func strict(raw []byte, out any) error {
	if !controlUnique(raw) {
		return ErrInvalid
	}
	d := json.NewDecoder(bytes.NewReader(raw))
	d.DisallowUnknownFields()
	if d.Decode(out) != nil || d.Decode(new(any)) != io.EOF {
		return ErrInvalid
	}
	return nil
}

type Owner struct {
	UID int `json:"uid"`
	GID int `json:"gid"`
}
type Component struct {
	ID          string             `json:"id"`
	Role        string             `json:"role"`
	StateOwner  Owner              `json:"state_owner"`
	ConfigOwner Owner              `json:"config_owner"`
	ConfigMode  uint32             `json:"config_mode"`
	SourceState string             `json:"source_state"`
	NodeID      string             `json:"node_id,omitempty"`
	LogPolicy   *LogPolicyPresence `json:"log_policy,omitempty"`
}
type LogPolicyPresence struct {
	Present bool   `json:"present"`
	SHA256  string `json:"sha256,omitempty"`
}

func (p *LogPolicyPresence) UnmarshalJSON(raw []byte) error {
	type presence LogPolicyPresence
	var value presence
	var fields map[string]json.RawMessage
	if strict(raw, &value) != nil || json.Unmarshal(raw, &fields) != nil || fields["present"] == nil || bytes.Equal(bytes.TrimSpace(fields["present"]), []byte("null")) {
		return ErrInvalid
	}
	if !value.Present && value.SHA256 != "" || value.Present && len(value.SHA256) != 64 {
		return ErrInvalid
	}
	*p = LogPolicyPresence(value)
	return nil
}

type Entry struct {
	Path   string `json:"path"`
	Size   int    `json:"size"`
	SHA256 string `json:"sha256"`
}
type Manifest struct {
	Contract         string       `json:"contract"`
	ID               string       `json:"id"`
	SnapshotAt       time.Time    `json:"snapshot_at"`
	ReleaseSHA256    string       `json:"release_sha256"`
	BuildCommit      string       `json:"build_commit"`
	ControllerSHA256 string       `json:"controller_sha256"`
	AgentSHA256      string       `json:"agent_sha256"`
	Database         DatabaseInfo `json:"database"`
	Components       []Component  `json:"components"`
	Directories      []string     `json:"directories"`
	Files            []Entry      `json:"files"`
	ReleaseSchema    int          `json:"release_schema,omitempty"`
}
type bundle struct {
	Manifest Manifest
	Files    map[string][]byte
}

func pack(b bundle, key []byte) ([]byte, error) {
	var plain bytes.Buffer
	gz := gzip.NewWriter(&plain)
	tw := tar.NewWriter(gz)
	files := map[string][]byte{"manifest.json": jsonBytes(b.Manifest)}
	for n, data := range b.Files {
		files[n] = data
	}
	names := []string{}
	for n := range files {
		names = append(names, n)
	}
	sort.Strings(names)
	for _, name := range names {
		if !validRelative(name) {
			return nil, ErrInvalid
		}
		data := files[name]
		if e := tw.WriteHeader(&tar.Header{Name: name, Mode: 0600, Typeflag: tar.TypeReg, Size: int64(len(data))}); e != nil {
			return nil, e
		}
		if _, e := tw.Write(data); e != nil {
			return nil, e
		}
	}
	if e := tw.Close(); e != nil {
		return nil, e
	}
	if e := gz.Close(); e != nil {
		return nil, e
	}
	defer clear(plain.Bytes())
	if plain.Len() > maxArchive-64 {
		return nil, ErrInvalid
	}
	block, e := aes.NewCipher(key)
	if e != nil {
		return nil, ErrInvalid
	}
	aead, e := cipher.NewGCMWithRandomNonce(block)
	if e != nil {
		return nil, ErrInvalid
	}
	return append([]byte(magic), aead.Seal(nil, nil, plain.Bytes(), []byte(magic))...), nil
}
func unpack(raw, key []byte) (bundle, error) {
	out := bundle{Files: map[string][]byte{}}
	if len(raw) > maxArchive || !bytes.HasPrefix(raw, []byte(magic)) {
		return out, ErrInvalid
	}
	block, e := aes.NewCipher(key)
	if e != nil {
		return out, ErrInvalid
	}
	aead, e := cipher.NewGCMWithRandomNonce(block)
	if e != nil {
		return out, ErrInvalid
	}
	plain, e := aead.Open(nil, nil, raw[len(magic):], []byte(magic))
	if e != nil {
		return out, ErrInvalid
	}
	defer clear(plain)
	gz, e := gzip.NewReader(bytes.NewReader(plain))
	if e != nil {
		return out, ErrInvalid
	}
	defer gz.Close()
	tr := tar.NewReader(io.LimitReader(gz, maxExpanded+1))
	total := int64(0)
	seen := map[string]bool{}
	for {
		h, e := tr.Next()
		if e == io.EOF {
			break
		}
		if e != nil || h.Typeflag != tar.TypeReg || !validRelative(h.Name) || seen[h.Name] || h.Size < 0 || h.Size > maxFile || len(seen) > 32768 {
			eraseFiles(out.Files)
			return bundle{}, ErrInvalid
		}
		seen[h.Name] = true
		total += h.Size
		if total > maxExpanded {
			return bundle{}, ErrInvalid
		}
		data, e := io.ReadAll(io.LimitReader(tr, h.Size+1))
		if e != nil || int64(len(data)) != h.Size {
			return bundle{}, ErrInvalid
		}
		if h.Name == "manifest.json" {
			if strict(data, &out.Manifest) != nil {
				return bundle{}, ErrInvalid
			}
		} else {
			out.Files[h.Name] = data
		}
	}
	if out.Manifest.Contract != contract || out.Manifest.ID == "" || out.Manifest.SnapshotAt.IsZero() || len(out.Manifest.Files) != len(out.Files) || !seen["manifest.json"] {
		eraseFiles(out.Files)
		return bundle{}, ErrInvalid
	}
	inventory := map[string]bool{}
	for _, entry := range out.Manifest.Files {
		data, ok := out.Files[entry.Path]
		if !validRelative(entry.Path) || !ok || inventory[entry.Path] || len(data) != entry.Size || hash(data) != entry.SHA256 {
			eraseFiles(out.Files)
			return bundle{}, ErrInvalid
		}
		inventory[entry.Path] = true
	}
	return out, nil
}
