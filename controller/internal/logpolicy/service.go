// Package logpolicy persists administrative intent separately from local reports.
package logpolicy

import (
	"context"
	"crypto/sha256"
	"database/sql"
	"encoding/hex"
	"encoding/json"
	"errors"
	channel "github.com/nicccce/meshstrata/controller/internal/control"
	"github.com/nicccce/meshstrata/controller/internal/storage"
	"github.com/nicccce/meshstrata/controller/internal/storage/dbgen"
	"github.com/nicccce/meshstrata/internal/adminauth"
	"github.com/nicccce/meshstrata/internal/domain"
	"github.com/nicccce/meshstrata/internal/logging"
	"sync"
	"time"
)

type Service struct {
	DB        storage.Database
	Authority string
	Manager   *logging.Manager
	Channel   *channel.Server
	Guard     adminauth.Guard
	GetNode   func(context.Context, domain.ID) (domain.Node, error)
	mu        sync.Mutex
	nodes     map[domain.ID]*nodeRecord
	slots     chan struct{}
	Now       func() time.Time
}
type nodeRecord struct {
	session         domain.ID
	desiredRevision int64
	configured      bool
	report          *logging.PolicyReport
	code            string
	next            time.Time
	failures        int
	busy            bool
}
type Actual struct {
	State  string                `json:"state"`
	Report *logging.PolicyReport `json:"report"`
}
type Settings struct {
	Contract          string             `json:"contract"`
	Revision          int64              `json:"revision"`
	Configured        bool               `json:"configured"`
	Policy            logging.PolicySpec `json:"policy"`
	DebugUntil        *time.Time         `json:"debug_until"`
	DebugState        string             `json:"debug_state"`
	Controller        Actual             `json:"controller"`
	Replayed          bool               `json:"replayed"`
	OperationRevision int64              `json:"operation_revision"`
}
type NodeView struct {
	Contract        string                `json:"contract"`
	NodeID          domain.ID             `json:"node_id"`
	Connection      string                `json:"connection"`
	Capability      string                `json:"capability"`
	State           string                `json:"state"`
	DesiredRevision int64                 `json:"desired_revision"`
	Configured      bool                  `json:"configured"`
	Actual          *logging.PolicyReport `json:"actual"`
	ErrorCode       string                `json:"error_code,omitempty"`
}

func New(db storage.Database, authority string, m *logging.Manager, ch *channel.Server, guard adminauth.Guard, get func(context.Context, domain.ID) (domain.Node, error)) *Service {
	return &Service{DB: db, Authority: authority, Manager: m, Channel: ch, Guard: guard, GetNode: get, nodes: map[domain.ID]*nodeRecord{}, slots: make(chan struct{}, 4), Now: time.Now}
}
func (s *Service) desired(ctx context.Context) (Settings, *logging.ManagedPolicy, error) {
	var v Settings
	var cmd *logging.ManagedPolicy
	err := s.DB.Read(ctx, func(q *dbgen.Queries) error {
		row, e := q.GetSettings(ctx)
		if e != nil {
			return e
		}
		meta, e := q.B16LogMetadata(ctx)
		if e != nil {
			return e
		}
		v = Settings{Contract: "meshstrata.log-policy.v1", Revision: row.Revision, Configured: meta.Configured == 1, Policy: logging.PolicySpec{Level: row.LogLevel, FileBytes: row.LogFileBytes, Files: int(row.LogFiles), TotalBytes: row.LogTotalBytes, RetentionSeconds: row.LogRetentionSeconds}, DebugState: "stopped", Controller: Actual{State: "unavailable"}}
		if meta.DebugUntil.Valid {
			at, e := time.Parse(time.RFC3339Nano, meta.DebugUntil.String)
			if e != nil {
				return e
			}
			v.DebugUntil = &at
			v.DebugState = "active"
			if !s.Now().Before(at) {
				v.DebugState = "expired"
			}
		}
		if !v.Policy.Valid(!v.Configured) {
			return logging.ErrUnsafe
		}
		if v.Configured {
			cmd = &logging.ManagedPolicy{Authority: s.Authority, Revision: v.Revision, Policy: v.Policy, DebugUntil: v.DebugUntil}
			if !cmd.Valid() {
				return logging.ErrUnsafe
			}
		}
		return nil
	})
	return v, cmd, err
}
func matches(cmd *logging.ManagedPolicy, r *logging.PolicyReport) bool {
	if r == nil || r.Logging.State != "ready" {
		return false
	}
	if cmd == nil {
		return r.Source == "startup_config"
	}
	if r.Authority != cmd.Authority || r.Revision != cmd.Revision || r.Policy != cmd.Policy {
		return false
	}
	a, _ := json.Marshal(r.DebugUntil)
	b, _ := json.Marshal(cmd.DebugUntil)
	if string(a) != string(b) {
		return false
	}
	if r.DebugState == "restart_ended" && cmd.DebugUntil != nil && time.Now().Before(*cmd.DebugUntil) {
		return false
	}
	return true
}
func (s *Service) controller(v Settings, cmd *logging.ManagedPolicy, apply bool) Settings {
	if s.Manager == nil {
		return v
	}
	var r logging.PolicyReport
	var err error
	if apply && cmd != nil {
		r, err = s.Manager.Apply(*cmd)
	} else {
		r = s.Manager.Report()
	}
	v.Controller = Actual{State: "pending", Report: &r}
	if r.Logging.State != "ready" {
		v.Controller.State = "degraded"
	} else if err == nil && matches(cmd, &r) {
		v.Controller.State = "confirmed"
	}
	return v
}
func (s *Service) Get(ctx context.Context) (Settings, error) {
	v, cmd, e := s.desired(ctx)
	if e != nil {
		return v, e
	}
	return s.controller(v, cmd, false), nil
}

type Mutation struct {
	ExpectedRevision int64  `json:"expected_revision"`
	IdempotencyKey   string `json:"idempotency_key"`
}

func (m Mutation) valid() bool {
	if m.ExpectedRevision < 1 || m.ExpectedRevision >= 9007199254740991 || len(m.IdempotencyKey) < 1 || len(m.IdempotencyKey) > 128 {
		return false
	}
	for _, c := range m.IdempotencyKey {
		if c < '!' || c > '~' {
			return false
		}
	}
	return true
}

type SaveInput struct {
	Mutation
	Policy logging.PolicySpec `json:"policy"`
}
type DebugInput struct {
	Mutation
	DurationSeconds int64 `json:"duration_seconds"`
}

func problem(code string) error { return &domain.Problem{Code: domain.ErrorCode(code)} }
func (s *Service) change(ctx context.Context, kind string, m Mutation, policy *logging.PolicySpec, duration int64) (Settings, error) {
	if !m.valid() || kind == "save" && (policy == nil || !policy.Valid(false)) || kind == "start" && (duration < 1 || duration > 3600) {
		return Settings{}, problem("INVALID_ARGUMENT")
	}
	payload, _ := json.Marshal(struct {
		Kind     string
		Mutation Mutation
		Policy   *logging.PolicySpec
		Duration int64
	}{kind, m, policy, duration})
	hash := sha256.Sum256(payload)
	fp := hex.EncodeToString(hash[:])
	replayed := false
	var operation int64
	err := s.DB.Write(ctx, func(q *dbgen.Queries) error {
		old, e := q.B16LogRequest(ctx, m.IdempotencyKey)
		if e == nil {
			if old.Fingerprint != fp {
				return problem("IDEMPOTENCY_CONFLICT")
			}
			replayed = true
			operation = old.OperationRevision
			return nil
		}
		if !errors.Is(e, sql.ErrNoRows) {
			return e
		}
		row, e := q.GetSettings(ctx)
		if e != nil {
			return e
		}
		if row.Revision != m.ExpectedRevision {
			rev := domain.Revision(row.Revision)
			return &domain.Problem{Code: domain.RevisionConflict, CurrentRevision: &rev}
		}
		meta, e := q.B16LogMetadata(ctx)
		if e != nil {
			return e
		}
		if kind != "save" && meta.Configured == 0 {
			return problem("LOG_POLICY_NOT_CONFIGURED")
		}
		var affected int64
		if kind == "save" {
			affected, e = q.B16SaveLogPolicy(ctx, dbgen.B16SaveLogPolicyParams{LogLevel: policy.Level, LogFileBytes: policy.FileBytes, LogFiles: int64(policy.Files), LogTotalBytes: policy.TotalBytes, LogRetentionSeconds: policy.RetentionSeconds, Revision: m.ExpectedRevision})
		} else {
			affected, e = q.B16BumpLogRevision(ctx, m.ExpectedRevision)
		}
		if e != nil {
			return e
		}
		if affected != 1 {
			return problem("REVISION_CONFLICT")
		}
		until := sql.NullString{}
		if kind == "start" {
			until = sql.NullString{Valid: true, String: s.Now().UTC().Add(time.Duration(duration) * time.Second).Format(time.RFC3339Nano)}
		}
		if e = q.B16SaveLogMetadata(ctx, dbgen.B16SaveLogMetadataParams{Configured: 1, DebugUntil: until}); e != nil {
			return e
		}
		if e = q.B16PruneLogRequests(ctx); e != nil {
			return e
		}
		operation = row.Revision + 1
		return q.B16InsertLogRequest(ctx, dbgen.B16InsertLogRequestParams{RequestKey: m.IdempotencyKey, Fingerprint: fp, OperationRevision: operation, CreatedAt: s.Now().UTC().Format(time.RFC3339Nano)})
	})
	if err != nil {
		return Settings{}, err
	}
	v, cmd, err := s.desired(ctx)
	if err != nil {
		return v, err
	}
	v = s.controller(v, cmd, true)
	v.Replayed = replayed
	v.OperationRevision = operation
	return v, nil
}
func (s *Service) Save(ctx context.Context, in SaveInput) (Settings, error) {
	return s.change(ctx, "save", in.Mutation, &in.Policy, 0)
}
func (s *Service) StartDebug(ctx context.Context, in DebugInput) (Settings, error) {
	return s.change(ctx, "start", in.Mutation, nil, in.DurationSeconds)
}
func (s *Service) StopDebug(ctx context.Context, in Mutation) (Settings, error) {
	return s.change(ctx, "stop", in, nil, 0)
}
