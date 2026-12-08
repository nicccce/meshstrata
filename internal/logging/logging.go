package logging

import (
	"context"
	"errors"
	"io"
	"log/slog"
	"net/netip"
	"os"
	"regexp"
	"strings"
	"syscall"

	"github.com/nicccce/meshstrata/internal/domain"
)

// Only public diagnostic metadata crosses the logging boundary. In particular,
// error strings, request URLs/bodies, raw subprocess output and arbitrary slog
// groups are not serialized. Ordinary task codes/IDs and timing remain useful.
func New(output io.Writer, level string) *slog.Logger {
	var parsed slog.Level
	_ = parsed.UnmarshalText([]byte(level)) // configuration is validated by the caller
	return slog.New(&safeHandler{next: slog.NewJSONHandler(output, &slog.HandlerOptions{Level: parsed}), sink: output})
}

type safeHandler struct {
	manager *Manager
	next    slog.Handler
	sink    io.Writer
	attrs   []slog.Attr
}

func (h *safeHandler) Enabled(ctx context.Context, level slog.Level) bool {
	return h.next.Enabled(ctx, level)
}
func (h *safeHandler) Handle(ctx context.Context, record slog.Record) error {
	clean := slog.NewRecord(record.Time, record.Level, safeMessage(record.Message), record.PC)
	clean.AddAttrs(h.attrs...)
	record.Attrs(func(a slog.Attr) bool {
		if v, ok := safeAttr(a); ok {
			clean.AddAttrs(v)
		}
		return true
	})
	return h.next.Handle(ctx, clean)
}
func (h *safeHandler) WithAttrs(attrs []slog.Attr) slog.Handler {
	copy := *h
	copy.attrs = append([]slog.Attr(nil), h.attrs...)
	for _, a := range attrs {
		if v, ok := safeAttr(a); ok {
			copy.attrs = append(copy.attrs, v)
		}
	}
	return &copy
}

// There are no group-based diagnostics in the core runtime. Do not let an
// arbitrary group label bypass the public-field filter or carry a secret.
func (h *safeHandler) WithGroup(string) slog.Handler { copy := *h; return &copy }
func StatusOf(logger *slog.Logger) *Status {
	h, ok := logger.Handler().(*safeHandler)
	if !ok {
		return nil
	}
	sink, ok := h.sink.(interface{ Status() Status })
	if !ok {
		return nil
	}
	status := sink.Status()
	return &status
}

var messages = map[string]bool{
	"HTTP TLS handshake failed": true, "HTTP handler panic": true,
	"setup requires -input-stdin": true, "Unexpected command arguments": true, "Unknown command": true,
	"Invalid command flags": true, "Invalid configuration": true, "Local action failed": true,
	"Health check failed": true, "Component failed": true, "Write command output failed": true,
	"Logging initialization failed": true, "Controller started": true, "Controller stopped": true,
	"Controller HTTPS and node control ready": true, "Agent started": true, "Agent stopped": true,
	"Control command rejected": true, "Management certificate renewal unavailable": true, "Control client ready": true,
	"Mihomo application failed": true, "Observation collection failed": true, "Authenticated listener probe unavailable": true,
	"Observation unavailable": true, "Observation slot expired": true, "Observation not recorded": true,
	"Observation failed": true, "Observation recorded": true, "Observation requested": true,
	"Internal cleanup pending": true, "Internal cleanup admission": true, "Internal cleanup released": true,
	"Business operation remains pending": true, "Publication remains unaccepted": true, "Publication accepted": true,
}

func safeMessage(message string) string {
	if messages[message] {
		return message
	}
	if strings.HasPrefix(message, "http: TLS handshake error") {
		return "HTTP TLS handshake failed"
	}
	if strings.HasPrefix(message, "http: panic serving") {
		return "HTTP handler panic"
	}
	return "Runtime diagnostic"
}

var codePattern = regexp.MustCompile(`^[A-Z][A-Z0-9_]{0,63}$`)
var wordPattern = regexp.MustCompile(`^[a-z][a-z0-9_]{0,31}$`)
var digestPattern = regexp.MustCompile(`^[a-f0-9]{64}$`)

func publicString(v slog.Value) (string, bool) {
	v = v.Resolve()
	if v.Kind() == slog.KindString {
		return v.String(), true
	}
	switch value := v.Any().(type) {
	case domain.ID:
		return string(value), true
	case domain.ErrorCode:
		return string(value), true
	case domain.Protocol:
		return string(value), true
	}
	return "", false
}
func safeAttr(a slog.Attr) (slog.Attr, bool) {
	a.Value = a.Value.Resolve()
	switch a.Key {
	case "error":
		err, ok := a.Value.Any().(error)
		if !ok {
			return slog.Attr{}, false
		}
		return slog.String("error", errorCode(err)), true
	case "revision", "node_revision", "elapsed_ms", "age_ms", "ttl_ms":
		if a.Value.Kind() == slog.KindInt64 || a.Value.Kind() == slog.KindUint64 {
			return a, true
		}
		if v, ok := a.Value.Any().(domain.Revision); ok {
			return slog.Int64(a.Key, int64(v)), true
		}
	case "egress":
		if a.Value.Kind() == slog.KindBool {
			return a, true
		}
	case "publication", "route", "task", "node", "request", "session", "link":
		if v, ok := publicString(a.Value); ok && (v == "" || domain.ID(v).Valid()) {
			return slog.String(a.Key, v), true
		}
	case "digest":
		if v, ok := publicString(a.Value); ok && digestPattern.MatchString(v) {
			return slog.String(a.Key, v), true
		}
	case "code":
		if v, ok := publicString(a.Value); ok && (v == "" || codePattern.MatchString(v) || v == "correct_credential_no_echo" || v == "wrong_credential_inconclusive") {
			return slog.String(a.Key, v), true
		}
	case "component":
		if v, ok := publicString(a.Value); ok && (v == "controller" || v == "agent") {
			return slog.String(a.Key, v), true
		}
	case "stage", "mode", "protocol":
		if v, ok := publicString(a.Value); ok && wordPattern.MatchString(v) {
			return slog.String(a.Key, v), true
		}
	case "operation":
		if v, ok := publicString(a.Value); ok {
			kind, id, found := strings.Cut(v, "/")
			if found && wordPattern.MatchString(kind) && domain.ID(id).Valid() {
				return slog.String(a.Key, v), true
			}
		}
	case "listen_address", "control_address":
		if v, ok := publicString(a.Value); ok {
			if _, err := netip.ParseAddrPort(v); err == nil {
				return slog.String(a.Key, v), true
			}
		}
	case "health_socket":
		return slog.String(a.Key, "private_unix_socket"), true
	}
	return slog.Attr{}, false
}
func errorCode(err error) string {
	// These are the existing public setup CLI failures. Preserve their contract
	// without echoing general errors.New text, which may contain credentials.
	switch err.Error() {
	case "LOCAL_POLICY_DENIED", "SETUP_LOCAL_MISMATCH", "SETUP_PLAN_STALE", "SETUP_UNSUPPORTED", "SETUP_UNAVAILABLE":
		return err.Error()
	}
	var problem *domain.Problem
	if errors.As(err, &problem) && codePattern.MatchString(string(problem.Code)) {
		return string(problem.Code)
	}
	switch {
	case errors.Is(err, context.Canceled):
		return "CANCELLED"
	case errors.Is(err, context.DeadlineExceeded):
		return "DEADLINE_EXCEEDED"
	case errors.Is(err, syscall.ENOSPC), errors.Is(err, syscall.EDQUOT):
		return "NO_SPACE"
	case errors.Is(err, syscall.EFBIG):
		return "FILE_SIZE_LIMIT"
	case errors.Is(err, os.ErrPermission):
		return "PERMISSION_DENIED"
	case errors.Is(err, os.ErrNotExist):
		return "FILE_NOT_FOUND"
	case errors.Is(err, syscall.EADDRINUSE):
		return "ADDRESS_IN_USE"
	case errors.Is(err, syscall.ECONNREFUSED):
		return "CONNECTION_REFUSED"
	case errors.Is(err, ErrInUse):
		return "LOG_IN_USE"
	case errors.Is(err, ErrUnsafe):
		return "LOG_PATH_UNSAFE"
	default:
		return "OPERATION_FAILED"
	}
}
