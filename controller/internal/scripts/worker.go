package scripts

import (
	"context"
	"database/sql"
	"encoding/json"
	"errors"
	"log/slog"
	"sync"
	"time"

	"github.com/nicccce/meshstrata/controller/internal/storage/dbgen"
	"github.com/nicccce/meshstrata/controller/internal/traffic"
	"github.com/nicccce/meshstrata/internal/control"
	"github.com/nicccce/meshstrata/internal/domain"
)

// A lost provider response is not evidence that the request was harmless.
// Never replay a job that was queued or running when the Controller stopped.
func (s *Service) Recover(ctx context.Context) error {
	return s.db.Write(ctx, func(q *dbgen.Queries) error {
		if err := q.ScriptDisarmInterrupted(ctx); err != nil {
			return err
		}
		return q.ScriptRecover(ctx, time.Now().UnixMilli())
	})
}

func enqueue(ctx context.Context, q *dbgen.Queries, id, trigger string, rev, at int64) error {
	rid, err := domain.NewID("run")
	if err != nil {
		return err
	}
	if err = q.ScriptEnqueue(ctx, dbgen.ScriptEnqueueParams{ID: string(rid), JobID: id, Revision: rev, TriggerKind: trigger, StartedAt: at}); err != nil {
		return err
	}
	return q.ScriptPrune(ctx, id)
}

type command struct {
	Expected int64   `json:"expected_revision"`
	LastID   *string `json:"last_run_id"`
}

func (s *Service) action(ctx context.Context, id, op string, in command) error {
	if !domain.Revision(in.Expected).Valid() || in.LastID == nil {
		return invalid()
	}
	s.mu.Lock()
	defer s.mu.Unlock()
	err := s.db.Write(ctx, func(q *dbgen.Queries) error {
		if op == "cancel" {
			job, err := q.ScriptGet(ctx, id)
			if err != nil {
				return err
			}
			if job.Revision != in.Expected {
				return conflict()
			}
			run, err := q.ScriptActive(ctx, id)
			if err != nil {
				return err
			}
			if run.ID != *in.LastID {
				return conflict()
			}
			if run.State == "running" {
				stop := s.active[run.ID]
				if stop == nil {
					return conflict()
				}
				stop()
				return nil
			}
			if _, err = q.ScriptFinish(ctx, dbgen.ScriptFinishParams{ID: run.ID, State: "cancelled", FinishedAt: time.Now().UnixMilli()}); err != nil {
				return err
			}
			return q.ScriptPause(ctx, id)
		}
		j, err := checkIdle(ctx, q, id, in.Expected)
		if err != nil {
			return err
		}
		runs, err := q.ScriptRuns(ctx, id)
		if err != nil {
			return err
		}
		if len(runs) == 0 && *in.LastID != "" || len(runs) > 0 && *in.LastID != runs[0].ID {
			return conflict()
		}
		if op == "delete" {
			return q.ScriptDelete(ctx, id)
		}
		if err = s.allowed(j.Network != 0); err != nil {
			return err
		}
		if err = checkNode(ctx, q, j); err != nil {
			return err
		}
		return enqueue(ctx, q, id, "manual", j.Revision, time.Now().UnixMilli())
	})
	if err == nil {
		select {
		case s.wake <- struct{}{}:
		default:
		}
	}
	return err
}

type task struct {
	job   dbgen.ScriptJob
	run   dbgen.ScriptRun
	meter traffic.ScriptMeter
	ctx   context.Context
}

// Serialize claims and cancellation only. Containers never hold a DB transaction.
func (s *Service) claim(ctx context.Context, now time.Time) (task, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	var t task
	err := s.db.Write(ctx, func(q *dbgen.Queries) error {
		r, err := q.ScriptNext(ctx)
		if errors.Is(err, sql.ErrNoRows) {
			due, e := q.ScriptDue(ctx, now.UnixMilli())
			if e != nil {
				return e
			}
			if e = enqueue(ctx, q, due.ID, "scheduled", due.Revision, now.UnixMilli()); e != nil {
				return e
			}
			r, err = q.ScriptNext(ctx)
		}
		if err != nil {
			return err
		}
		j, err := q.ScriptGet(ctx, r.JobID)
		if err != nil {
			return err
		}
		if err = q.ScriptStart(ctx, dbgen.ScriptStartParams{ID: r.ID, StartedAt: now.UnixMilli()}); err != nil {
			return err
		}
		t.job, t.run = j, r
		if j.NodeID.Valid {
			t.meter, err = traffic.CaptureMeter(ctx, q, j.NodeID.String, now)
		}
		return err
	})
	if err == nil {
		t.ctx, s.active[t.run.ID] = context.WithCancel(ctx)
	}
	return t, err
}

func (s *Service) invoke(t task) result {
	j := t.job
	if j.Network != 0 && !s.network {
		return result{state: "failed", issue: "network_disabled"}
	}
	if j.SyncQuota != 0 && t.meter.Snapshot == "" {
		return result{state: "failed", issue: "quota_required"}
	}
	v, err := s.open(t.ctx, j)
	if err != nil {
		return result{state: "failed", issue: "key_unavailable"}
	}
	res := s.execute(t.ctx, request{Source: v.Source, Secret: v.Secret, Language: j.Language, Trigger: t.run.TriggerKind,
		NodeID: j.NodeID.String, Quota: t.meter.Snapshot, RunID: t.run.ID, Timeout: j.TimeoutSeconds, Network: j.Network != 0})
	var a, b bool
	res.stdout, a = cleanOutput(res.stdout, v.Secret, 8192)
	res.stderr, b = cleanOutput(res.stderr, v.Secret, 4096)
	res.truncated = res.truncated || a || b
	return res
}

// Read only the exact keys documented by the script protocol. Keep byte counts
// as decimal text across the boundary, even above JavaScript's safe integers.
func readReport(stdout string) (status, used string, pause bool) {
	raw := []byte(stdout)
	var fields map[string]json.RawMessage
	if !control.UniqueJSON(raw) || json.Unmarshal(raw, &fields) != nil {
		return "", "", false
	}
	pause = string(fields["pause_schedule"]) == "true"
	if s, present := fields["status"]; present && (json.Unmarshal(s, &status) != nil || status == "") {
		return "", "", pause
	}
	switch status {
	case "", "ok", "warning", "error":
	default:
		return "", "", pause
	}
	val := fields["used_bytes"]
	if len(val) > 0 && val[0] == '"' {
		_ = json.Unmarshal(val, &used)
	} else {
		used = string(val)
	}
	return status, used, pause
}

func (s *Service) finish(t task, res result, now time.Time) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	defer delete(s.active, t.run.ID)
	defer s.active[t.run.ID]()
	if t.ctx.Err() != nil {
		res.state = "cancelled"
	}
	ctx, stop := context.WithTimeout(context.Background(), 5*time.Second)
	defer stop()
	return s.db.Write(ctx, func(q *dbgen.Queries) error {
		j, err := q.ScriptGet(ctx, t.job.ID)
		if err != nil {
			return err
		}
		p := dbgen.ScriptFinishParams{ID: t.run.ID, FinishedAt: now.UnixMilli(), State: res.state,
			Stdout: res.stdout, Stderr: res.stderr, Truncated: bit(res.truncated), Issue: res.issue}
		if res.code != nil {
			p.ExitCode = sql.NullInt64{Int64: *res.code, Valid: true}
		}
		if j.Revision != t.run.Revision {
			p.State, p.Issue = "cancelled", "node_removed"
		}
		pause := p.State == "cancelled" || p.State == "timeout" || p.Issue != ""
		if p.State == "success" {
			var value string
			if !res.truncated {
				var requested bool
				p.ReportStatus, value, requested = readReport(p.Stdout)
				pause = pause || requested
			}
			if j.SyncQuota != 0 {
				synced := false
				if value != "" && p.ReportStatus != "error" {
					synced, err = t.meter.Calibrate(ctx, q, j.NodeID.String, value, now)
					if err != nil {
						return err
					}
				}
				if synced {
					p.Synced = 1
				} else {
					p.State, p.Issue = "failed", "quota_rejected"
				}
			}
		}
		n, err := q.ScriptFinish(ctx, p)
		if err != nil {
			return err
		}
		if n != 1 {
			return conflict()
		}
		if pause {
			return q.ScriptPause(ctx, j.ID)
		}
		return q.ScriptReschedule(ctx, dbgen.ScriptRescheduleParams{ID: j.ID, NextAt: now.UnixMilli() + j.IntervalMinutes*60000})
	})
}

func (s *Service) Run(ctx context.Context) error {
	if s.runtime == "" {
		<-ctx.Done()
		return nil
	}
	var wg sync.WaitGroup
	for range 2 {
		wg.Go(func() {
			tick := time.NewTicker(3 * time.Second)
			defer tick.Stop()
			for ctx.Err() == nil {
				t, err := s.claim(ctx, time.Now().UTC())
				if err == nil {
					if err := s.finish(t, s.invoke(t), time.Now().UTC()); err != nil {
						slog.Error("script result could not be committed", "run_id", t.run.ID)
					}
					continue
				}
				if !errors.Is(err, sql.ErrNoRows) && ctx.Err() == nil {
					slog.Error("script queue unavailable")
				}
				select {
				case <-ctx.Done():
					return
				case <-tick.C:
				case <-s.wake:
				}
			}
		})
	}
	wg.Wait()
	return nil
}
