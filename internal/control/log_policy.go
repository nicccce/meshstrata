package control

import (
	"bytes"
	"encoding/json"
	"errors"
	"github.com/nicccce/meshstrata/internal/domain"
	"github.com/nicccce/meshstrata/internal/logging"
	"io"
	"strings"
	"time"
)

const LogPolicySuffix = ".log-policy-v1"

func LogPolicyBase(offer string) (base string, resources, logs, usage, policy bool) {
	without, policy := strings.CutSuffix(offer, LogPolicySuffix)
	base, resources, logs, usage = UsageBase(without)
	if policy && !resources {
		return offer, false, false, false, false
	}
	return base, resources, logs, usage, policy
}

type LogPolicyMessage struct {
	Type      string                 `json:"type"`
	NodeID    domain.ID              `json:"node_id"`
	SessionID domain.ID              `json:"session_id"`
	RequestID domain.ID              `json:"request_id"`
	Deadline  *time.Time             `json:"deadline,omitempty"`
	Desired   *logging.ManagedPolicy `json:"desired,omitempty"`
	Report    *logging.PolicyReport  `json:"report,omitempty"`
	ErrorCode string                 `json:"error_code,omitempty"`
}

var ErrLogPolicyMessage = errors.New("invalid log policy message")

func DecodeLogPolicy(raw []byte, node, session domain.ID) (LogPolicyMessage, error) {
	var m LogPolicyMessage
	if len(raw) > 8192 || !UniqueJSON(raw) {
		return m, ErrLogPolicyMessage
	}
	d := json.NewDecoder(bytes.NewReader(raw))
	d.DisallowUnknownFields()
	if d.Decode(&m) != nil || d.Decode(new(any)) != io.EOF || m.NodeID != node || !node.Valid() || m.SessionID != session || !session.Valid() || !m.RequestID.Valid() {
		return m, ErrLogPolicyMessage
	}
	switch m.Type {
	case "log_policy_query":
		if m.Deadline == nil || m.Deadline.IsZero() || m.Report != nil || m.ErrorCode != "" || m.Desired != nil && !m.Desired.Valid() {
			return m, ErrLogPolicyMessage
		}
	case "log_policy_report":
		if m.Deadline != nil || m.Desired != nil || m.Report == nil && m.ErrorCode == "" {
			return m, ErrLogPolicyMessage
		}
		if m.Report != nil && !m.Report.Valid() {
			return m, ErrLogPolicyMessage
		}
		switch m.ErrorCode {
		case "", "LOG_POLICY_BUSY", "LOG_POLICY_UNAVAILABLE", "LOG_POLICY_CONFLICT", "LOG_POLICY_TIMEOUT":
		default:
			return m, ErrLogPolicyMessage
		}
	default:
		return m, ErrLogPolicyMessage
	}
	return m, nil
}
