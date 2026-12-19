package traffic

import (
	"context"
	"encoding/json"
	"time"

	"github.com/nicccce/meshstrata/controller/internal/storage/dbgen"
	"github.com/nicccce/meshstrata/internal/control"
	"github.com/nicccce/meshstrata/internal/domain"
)

// ScriptMeter is captured before starting a job. Never silently calibrate a
// different policy, another billing cycle, or a newer administrator reading.
type ScriptMeter struct {
	Snapshot string
	revision int64
	reset    time.Time
}

func CaptureMeter(ctx context.Context, q *dbgen.Queries, id string, now time.Time) (ScriptMeter, error) {
	m, err := quotaConfig(ctx, q, id)
	if err != nil {
		return ScriptMeter{}, err
	}
	if m.LimitBytes == 0 {
		return ScriptMeter{}, nil
	}
	view, err := readQuota(ctx, q, m, now, false)
	if err != nil {
		return ScriptMeter{}, err
	}
	data, err := json.Marshal(view)
	return ScriptMeter{Snapshot: string(data), revision: m.Revision, reset: view.Usage.ResetsAt}, err
}

func (before ScriptMeter) Calibrate(ctx context.Context, q *dbgen.Queries, id, used string, now time.Time) (bool, error) {
	n, ok := parseBytes(used)
	if !ok || before.revision == 0 || !now.Before(before.reset) {
		return false, nil
	}
	m, err := quotaConfig(ctx, q, id)
	if err != nil {
		return false, err
	}
	if m.Revision != before.revision || m.Revision >= int64(domain.MaxRevision) {
		return false, nil
	}
	m.BaselineSlot = control.TrafficSlot(now)
	m.BaselineBytes = n
	m.Revision++
	return true, q.SaveTrafficQuota(ctx, dbgen.SaveTrafficQuotaParams(m))
}
