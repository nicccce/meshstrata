package control

import (
	"bytes"
	"encoding/json"
	"errors"
	"io"
	"strings"

	"github.com/nicccce/meshstrata/internal/domain"
	"github.com/nicccce/meshstrata/internal/logging"
)

// The log extension uses the session ID already negotiated for resources.
const LogTailSuffix = ".logs-v1"

func LogTailBase(offer string) (base string, resources, logs bool) {
	withoutLogs, logs := strings.CutSuffix(offer, LogTailSuffix)
	base, resources = ResourceBase(withoutLogs)
	if logs && !resources {
		return offer, false, false
	}
	return base, resources, logs
}

type LogLimits struct {
	MaxLines int `json:"max_lines"`
	MaxBytes int `json:"max_bytes"`
}

func (v LogLimits) Valid() bool {
	return v.MaxLines >= 1 && v.MaxLines <= logging.MaxTailLines && v.MaxBytes >= 1 && v.MaxBytes <= logging.MaxTailBytes
}

type LogMessage struct {
	Type      string              `json:"type"`
	NodeID    domain.ID           `json:"node_id"`
	SessionID domain.ID           `json:"session_id"`
	RequestID domain.ID           `json:"request_id"`
	Limits    *LogLimits          `json:"limits,omitempty"`
	Result    *logging.TailResult `json:"result,omitempty"`
	ErrorCode string              `json:"error_code,omitempty"`
}

var ErrLogMessage = errors.New("invalid log tail message")

func DecodeLogMessage(data []byte, node, session domain.ID) (LogMessage, error) {
	var m LogMessage
	if len(data) > logging.MaxTailBytes+1024 || !UniqueJSON(data) {
		return m, ErrLogMessage
	}
	dec := json.NewDecoder(bytes.NewReader(data))
	dec.DisallowUnknownFields()
	if dec.Decode(&m) != nil || dec.Decode(new(any)) != io.EOF || m.NodeID != node || m.SessionID != session || !m.RequestID.Valid() {
		return m, ErrLogMessage
	}
	switch m.Type {
	case "log_query":
		if m.Limits == nil || !m.Limits.Valid() || m.Result != nil || m.ErrorCode != "" {
			return m, ErrLogMessage
		}
	case "log_result":
		if m.Limits != nil || (m.Result == nil) == (m.ErrorCode == "") {
			return m, ErrLogMessage
		}
		switch m.ErrorCode {
		case "", "LOG_BUSY", "LOG_TIMEOUT", "LOG_UNAVAILABLE":
		default:
			return m, ErrLogMessage
		}
	default:
		return m, ErrLogMessage
	}
	return m, nil
}

// Reuse the same public field and message policy when accepting a remote
// peer's response. The requested budget covers canonical JSON lines plus LF.
func (v LogLimits) CheckResult(result *logging.TailResult) error {
	if result == nil || result.Records == nil || len(result.Records) > v.MaxLines || result.Skipped < 0 || result.Skipped > logging.MaxTailBytes {
		return ErrLogMessage
	}
	left := v.MaxBytes
	for i, record := range result.Records {
		raw, err := json.Marshal(record)
		if err != nil {
			return ErrLogMessage
		}
		clean, ok := logging.FilterTailRecord(raw)
		if !ok {
			return ErrLogMessage
		}
		result.Records[i] = clean
		raw, err = json.Marshal(clean)
		left -= len(raw) + 1
		if err != nil || left < 0 {
			return ErrLogMessage
		}
	}
	return nil
}
