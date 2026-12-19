// Package scripts schedules administrator-authored checks on the Controller.
// No script, credential or command is ever sent over the Agent control plane.
package scripts

import (
	"context"
	"database/sql"
	"encoding/json"
	"errors"
	"strings"
	"sync"
	"time"
	"unicode"

	"github.com/nicccce/meshstrata/controller/internal/storage"
	"github.com/nicccce/meshstrata/controller/internal/storage/dbgen"
	"github.com/nicccce/meshstrata/internal/domain"
	"github.com/nicccce/meshstrata/internal/secretstore"
)

type Service struct {
	db      storage.Database
	cipher  secretstore.Cipher
	runtime string
	network bool
	execute runner
	wake    chan struct{}
	mu      sync.Mutex
	active  map[string]context.CancelFunc
}

func New(db storage.Database, cipher secretstore.Cipher, runtime string, network bool) *Service {
	return &Service{db: db, cipher: cipher, runtime: runtime, network: network, execute: containerRunner(runtime), wake: make(chan struct{}, 2), active: map[string]context.CancelFunc{}}
}

type fields struct {
	Name      string `json:"name"`
	Language  string `json:"language"`
	NodeID    string `json:"node_id"`
	SyncQuota bool   `json:"sync_quota"`
	Network   bool   `json:"network"`
	Interval  int64  `json:"interval_minutes"`
	Timeout   int64  `json:"timeout_seconds"`
	Enabled   bool   `json:"enabled"`
}

type input struct {
	fields
	Expected int64   `json:"expected_revision"`
	Source   string  `json:"source"`
	Secret   *string `json:"secret,omitempty"`
}

type summary struct {
	fields
	ID         string `json:"id"`
	Revision   int64  `json:"revision"`
	HasSecret  bool   `json:"has_secret"`
	Next       int64  `json:"next_at"`
	LastState  string `json:"last_state"`
	LastStatus string `json:"last_status"`
	LastAt     int64  `json:"last_at"`
}

type runView struct {
	ID        string `json:"id"`
	Revision  int64  `json:"revision"`
	Trigger   string `json:"trigger"`
	State     string `json:"state"`
	Started   int64  `json:"started_at"`
	Finished  int64  `json:"finished_at"`
	Exit      *int64 `json:"exit_code"`
	Stdout    string `json:"stdout"`
	Stderr    string `json:"stderr"`
	Truncated bool   `json:"truncated"`
	Issue     string `json:"issue"`
	Synced    bool   `json:"synced"`
}

type detail struct {
	summary
	Source string    `json:"source"`
	Runs   []runView `json:"runs"`
}

type material struct {
	Source string `json:"source"`
	Secret string `json:"secret"`
}

func bind(id string) secretstore.Binding {
	return secretstore.Binding{Ref: domain.ID(id), Purpose: "script_job"}
}
func (s *Service) open(ctx context.Context, j dbgen.ScriptJob) (material, error) {
	raw, err := s.cipher.Open(ctx, bind(j.ID), secretstore.Sealed{KeyID: j.KeyID, Ciphertext: j.Payload})
	if err != nil {
		return material{}, err
	}
	defer clear(raw)
	var value material
	err = json.Unmarshal(raw, &value)
	return value, err
}

func bit(v bool) int64 {
	if v {
		return 1
	}
	return 0
}
func problem(code string) error { return &domain.Problem{Code: domain.ErrorCode(code)} }
func conflict() error           { return problem("REVISION_CONFLICT") }
func invalid() error            { return problem("INVALID_ARGUMENT") }

func (s *Service) list(ctx context.Context) ([]summary, error) {
	items := []summary{}
	err := s.db.Read(ctx, func(q *dbgen.Queries) error {
		jobs, err := q.ScriptList(ctx)
		for _, j := range jobs {
			items = append(items, summary{
				fields: fields{j.Name, j.Language, j.NodeID.String, j.SyncQuota != 0, j.Network != 0, j.IntervalMinutes, j.TimeoutSeconds, j.Enabled != 0},
				ID:     j.ID, Revision: j.Revision, HasSecret: j.HasSecret != 0, Next: j.NextAt, LastState: j.LastState, LastAt: j.LastAt, LastStatus: j.LastStatus})
		}
		return err
	})
	return items, err
}

func (s *Service) get(ctx context.Context, id string) (detail, error) {
	var j dbgen.ScriptJob
	var runs []dbgen.ScriptRun
	err := s.db.Read(ctx, func(q *dbgen.Queries) error {
		var e error
		j, e = q.ScriptGet(ctx, id)
		if e != nil {
			return e
		}
		runs, e = q.ScriptRuns(ctx, id)
		return e
	})
	if err != nil {
		return detail{}, err
	}
	value, err := s.open(ctx, j)
	if err != nil {
		return detail{}, err
	}
	d := detail{Source: value.Source, Runs: []runView{}, summary: summary{
		fields: fields{j.Name, j.Language, j.NodeID.String, j.SyncQuota != 0, j.Network != 0, j.IntervalMinutes, j.TimeoutSeconds, j.Enabled != 0},
		ID:     j.ID, Revision: j.Revision, HasSecret: j.HasSecret != 0, Next: j.NextAt}}
	for _, r := range runs {
		v := runView{ID: r.ID, Revision: r.Revision, Trigger: r.TriggerKind, State: r.State, Started: r.StartedAt, Finished: r.FinishedAt,
			Stdout: r.Stdout, Stderr: r.Stderr, Truncated: r.Truncated != 0, Issue: r.Issue, Synced: r.Synced != 0}
		if r.ExitCode.Valid {
			v.Exit = &r.ExitCode.Int64
		}
		d.Runs = append(d.Runs, v)
	}
	if len(runs) > 0 {
		d.LastAt, d.LastState, d.LastStatus = runs[0].StartedAt, runs[0].State, runs[0].ReportStatus
	}
	return d, nil
}

func checkIdle(ctx context.Context, q *dbgen.Queries, id string, expected int64) (dbgen.ScriptJob, error) {
	j, err := q.ScriptGet(ctx, id)
	if errors.Is(err, sql.ErrNoRows) && expected == 0 {
		return dbgen.ScriptJob{}, nil
	}
	if err != nil {
		return j, err
	}
	if j.Revision != expected {
		return j, conflict()
	}
	_, err = q.ScriptActive(ctx, id)
	if err == nil {
		return j, problem("SCRIPT_BUSY")
	}
	if !errors.Is(err, sql.ErrNoRows) {
		return j, err
	}
	return j, nil
}

func checkNode(ctx context.Context, q *dbgen.Queries, j dbgen.ScriptJob) error {
	if !j.NodeID.Valid {
		return nil
	}
	node, err := q.GetNode(ctx, j.NodeID.String)
	if err != nil {
		return err
	}
	if node.RemovedAt.Valid {
		return sql.ErrNoRows
	}
	if j.SyncQuota != 0 {
		m, err := q.GetTrafficQuota(ctx, j.NodeID.String)
		if errors.Is(err, sql.ErrNoRows) || err == nil && m.LimitBytes == 0 {
			return problem("QUOTA_REQUIRED")
		}
		return err
	}
	return nil
}

func (s *Service) allowed(network bool) error {
	if s.runtime == "" {
		return problem("SCRIPT_DISABLED")
	}
	if network && !s.network {
		return problem("SCRIPT_NETWORK_DISABLED")
	}
	return nil
}

func (s *Service) save(ctx context.Context, id string, in input) error {
	in.Name = strings.TrimSpace(in.Name)
	if in.Name == "" || len(in.Name) > 120 || strings.IndexFunc(in.Name, unicode.IsControl) >= 0 ||
		in.Expected < 0 || in.Expected >= int64(domain.MaxRevision) || in.Language != "python" && in.Language != "shell" ||
		in.Interval < 1 || in.Interval > 10080 || in.Timeout < 1 || in.Timeout > 300 ||
		in.NodeID != "" && (!domain.ID(in.NodeID).Valid() || !strings.HasPrefix(in.NodeID, "node_")) || in.SyncQuota && in.NodeID == "" ||
		len(in.Source) > 32768 || strings.TrimSpace(in.Source) == "" || strings.ContainsRune(in.Source, 0) ||
		in.Secret != nil && (len(*in.Secret) > 4096 || strings.ContainsRune(*in.Secret, 0)) {
		return invalid()
	}
	if in.Enabled {
		if err := s.allowed(in.Network); err != nil {
			return err
		}
	}
	v := material{Source: in.Source}
	if in.Secret != nil {
		v.Secret = *in.Secret
	} else if in.Expected > 0 {
		var old dbgen.ScriptJob
		err := s.db.Read(ctx, func(q *dbgen.Queries) error { var e error; old, e = q.ScriptGet(ctx, id); return e })
		if err != nil {
			return err
		}
		if old.Revision != in.Expected {
			return conflict()
		}
		previous, err := s.open(ctx, old)
		if err != nil {
			return err
		}
		v.Secret = previous.Secret
	}
	raw, err := json.Marshal(v)
	if err != nil {
		return err
	}
	defer clear(raw)
	sealed, err := s.cipher.Seal(ctx, bind(id), raw)
	if err != nil {
		return err
	}
	j := dbgen.ScriptJob{
		ID: id, Revision: in.Expected + 1, Name: in.Name, Language: in.Language, NodeID: sql.NullString{String: in.NodeID, Valid: in.NodeID != ""},
		Network: bit(in.Network), SyncQuota: bit(in.SyncQuota), IntervalMinutes: in.Interval, TimeoutSeconds: in.Timeout,
		Enabled: bit(in.Enabled), KeyID: sealed.KeyID, Payload: sealed.Ciphertext, HasSecret: bit(v.Secret != "")}
	if in.Enabled {
		j.NextAt = time.Now().UnixMilli() + in.Interval*60000
	}
	return s.db.Write(ctx, func(q *dbgen.Queries) error {
		if _, err := checkIdle(ctx, q, id, in.Expected); err != nil {
			return err
		}
		if in.Expected == 0 {
			count, err := q.ScriptCount(ctx)
			if err != nil {
				return err
			}
			if count >= 64 {
				return problem("SCRIPT_LIMIT")
			}
		}
		if err := checkNode(ctx, q, j); err != nil {
			return err
		}
		return q.ScriptSave(ctx, dbgen.ScriptSaveParams(j))
	})
}
