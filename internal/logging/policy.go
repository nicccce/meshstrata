package logging

import (
	"encoding/json"
	"errors"
	"log/slog"
	"time"
)

// PolicySpec is bounded administrative metadata, never a log path or output sink.
type PolicySpec struct {
	Level            string `json:"level"`
	FileBytes        int64  `json:"file_bytes"`
	Files            int    `json:"files"`
	TotalBytes       int64  `json:"total_bytes"`
	RetentionSeconds int64  `json:"retention_seconds"`
}

func Spec(level string, p Policy) PolicySpec {
	return PolicySpec{level, p.FileBytes, p.Files, p.TotalBytes, int64(p.Retention / time.Second)}
}
func (p PolicySpec) Local() Policy {
	return Policy{p.FileBytes, p.Files, p.TotalBytes, time.Duration(p.RetentionSeconds) * time.Second}
}
func (p PolicySpec) Valid(legacy bool) bool {
	var parsed slog.Level
	levelOK := p.Level == "error" || p.Level == "warn" || p.Level == "info"
	if legacy && len(p.Level) <= 32 && parsed.UnmarshalText([]byte(p.Level)) == nil {
		levelOK = true
	}
	return levelOK && p.RetentionSeconds >= 1 && p.RetentionSeconds <= 315360000 && p.Local().Validate() == nil
}

type ManagedPolicy struct {
	Authority  string     `json:"authority"`
	Revision   int64      `json:"revision"`
	Policy     PolicySpec `json:"policy"`
	DebugUntil *time.Time `json:"debug_until"`
}

func (p ManagedPolicy) Valid() bool {
	return len(p.Authority) >= 16 && len(p.Authority) <= 64 && p.Revision > 0 && p.Revision <= 9007199254740991 && p.Policy.Valid(false) && (p.DebugUntil == nil || !p.DebugUntil.IsZero())
}
func (p ManagedPolicy) Equal(other ManagedPolicy) bool {
	a, _ := json.Marshal(p)
	b, _ := json.Marshal(other)
	return string(a) == string(b)
}

type PolicyHealth struct {
	State   string `json:"state"`
	Code    string `json:"code,omitempty"`
	Dropped string `json:"dropped"`
}
type PolicyReport struct {
	Authority      string       `json:"authority,omitempty"`
	Revision       int64        `json:"revision"`
	Source         string       `json:"source"`
	Policy         PolicySpec   `json:"policy"`
	EffectiveLevel string       `json:"effective_level"`
	DebugUntil     *time.Time   `json:"debug_until"`
	DebugState     string       `json:"debug_state"`
	ObservedAt     time.Time    `json:"observed_at"`
	Logging        PolicyHealth `json:"logging"`
}

func (p PolicyReport) Valid() bool {
	if !p.Policy.Valid(true) || p.ObservedAt.IsZero() || p.Revision < 0 || p.Revision > 9007199254740991 {
		return false
	}
	if p.Source != "startup_config" && p.Source != "management" {
		return false
	}
	if p.Source == "management" && (len(p.Authority) < 16 || len(p.Authority) > 64 || p.Revision == 0) {
		return false
	}
	if p.Source == "startup_config" && (p.Revision != 0 || p.Authority != "") {
		return false
	}
	switch p.DebugState {
	case "active", "expired", "stopped", "restart_ended":
	default:
		return false
	}
	if p.DebugState == "active" {
		if p.DebugUntil == nil || p.EffectiveLevel != "debug" {
			return false
		}
	} else if p.EffectiveLevel != p.Policy.Level {
		return false
	}
	if p.Logging.State != "ready" && p.Logging.State != "degraded" {
		return false
	}
	if len(p.Logging.Code) > 64 {
		return false
	}
	for _, c := range p.Logging.Code {
		if !(c >= 'A' && c <= 'Z' || c >= '0' && c <= '9' || c == '_') {
			return false
		}
	}
	if p.Logging.Dropped == "" {
		return false
	}
	for _, c := range p.Logging.Dropped {
		if c < '0' || c > '9' {
			return false
		}
	}
	return true
}

var ErrPolicyConflict = errors.New("log policy revision or authority conflict")
var ErrPolicyPersist = errors.New("log policy persistence unavailable")
