package traffic

import (
	"context"
	"database/sql"
	"errors"
	"math/big"
	"strconv"
	"time"

	"github.com/nicccce/meshstrata/controller/internal/storage/dbgen"
	"github.com/nicccce/meshstrata/internal/control"
	"github.com/nicccce/meshstrata/internal/domain"
)

type quotaPolicy struct {
	Interface   string `json:"interface"`
	Direction   string `json:"direction"`
	LimitBytes  string `json:"limit_bytes"`
	WarnPercent int64  `json:"warn_percent"`
	ResetDay    int64  `json:"reset_day"`
	UTCOffset   *int64 `json:"utc_offset"` // UTC (0) is an explicit choice
}

type quotaView struct {
	NodeID     string          `json:"node_id"`
	Revision   domain.Revision `json:"revision"`
	Interfaces []string        `json:"interfaces"`
	Policy     *quotaPolicy    `json:"policy"`
	Usage      *quotaUsage     `json:"usage"`
}

type quotaUsage struct {
	StartsAt        time.Time  `json:"starts_at"`
	ResetsAt        time.Time  `json:"resets_at"`
	AsOf            time.Time  `json:"as_of"`
	BaselineAt      *time.Time `json:"baseline_at,omitempty"`
	BaselineBytes   string     `json:"baseline_bytes,omitempty"`
	LastObservedAt  *time.Time `json:"last_observed_at,omitempty"`
	SampleCount     int64      `json:"sample_count"`
	ExpectedSamples int64      `json:"expected_samples"`
	Status          string     `json:"status"`
	UsedBytes       *string    `json:"used_bytes"`
	RemainingBytes  *string    `json:"remaining_bytes"`
}

// Construct each boundary from the original day, so a short February doesn't
// change the next March reset. A slot ending exactly at a reset belongs to
// the previous billing period.
func billingCycle(now time.Time, day, offset int64) (time.Time, time.Time) {
	zone := time.FixedZone("", int(offset)*3600)
	local := now.In(zone)
	boundary := func(month time.Month) time.Time {
		last := time.Date(local.Year(), month+1, 0, 0, 0, 0, 0, zone)
		return time.Date(local.Year(), month, min(int(day), last.Day()), 0, 0, 0, 0, zone).UTC()
	}
	month := local.Month()
	if now.Before(boundary(month)) {
		month--
	}
	return boundary(month), boundary(month + 1)
}

func quotaUsageAt(ctx context.Context, q *dbgen.Queries, m dbgen.NodeTrafficQuota, now time.Time) (*quotaUsage, error) {
	start, reset := billingCycle(now, m.ResetDay, m.UtcOffset)
	end := control.TrafficSlot(now)
	u := &quotaUsage{StartsAt: start, ResetsAt: reset, AsOf: time.Unix(end*60, 0).UTC(), Status: "unknown"}
	params := dbgen.TrafficQuotaUsageParams{NodeID: m.NodeID, InterfaceName: m.InterfaceName, StartSlot: control.TrafficSlot(start), EndSlot: end}
	var used big.Int
	if m.BaselineSlot >= params.StartSlot && m.BaselineSlot <= end {
		params.StartSlot = m.BaselineSlot
		at := time.Unix(m.BaselineSlot*60, 0).UTC()
		u.BaselineAt = &at
		used.SetInt64(m.BaselineBytes)
		u.BaselineBytes = used.String()
	} else if m.ResetDay == 1 && m.UtcOffset == 8 {
		params.CalendarMonth = 1
	}
	u.ExpectedSamples = end - params.StartSlot
	rows, err := q.TrafficQuotaUsage(ctx, params)
	if err != nil {
		return nil, err
	}
	var latest int64
	for _, row := range rows {
		latest = max(latest, row.LastSlot)
		u.SampleCount += row.Samples
		if m.Direction != "tx" {
			addBytes(&used, row.RxHigh, row.RxLow)
		}
		if m.Direction != "rx" {
			addBytes(&used, row.TxHigh, row.TxLow)
		}
	}
	if latest > 0 {
		at := time.Unix(latest*60, 0).UTC()
		u.LastObservedAt = &at
	}
	if u.SampleCount == 0 && u.BaselineAt == nil {
		return u, nil
	}

	limit := big.NewInt(m.LimitBytes)
	remaining := new(big.Int).Sub(limit, &used)
	u.Status = "normal"
	if remaining.Sign() <= 0 {
		u.Status = "exhausted"
		remaining.SetInt64(0)
	} else if new(big.Int).Mul(&used, big.NewInt(100)).Cmp(new(big.Int).Mul(limit, big.NewInt(m.WarnPercent))) >= 0 {
		u.Status = "warning"
	}
	u.UsedBytes, u.RemainingBytes = new(used.String()), new(remaining.String())
	return u, nil
}

func quotaConfig(ctx context.Context, q *dbgen.Queries, id string) (dbgen.NodeTrafficQuota, error) {
	node, err := q.GetNode(ctx, id)
	if errors.Is(err, sql.ErrNoRows) || node.RemovedAt.Valid {
		return dbgen.NodeTrafficQuota{}, &domain.Problem{Code: domain.NotFound}
	}
	if err != nil {
		return dbgen.NodeTrafficQuota{}, err
	}
	cfg, err := q.GetTrafficQuota(ctx, id)
	if errors.Is(err, sql.ErrNoRows) {
		return dbgen.NodeTrafficQuota{NodeID: id, Revision: 1}, nil
	}
	return cfg, err
}

func readQuota(ctx context.Context, q *dbgen.Queries, m dbgen.NodeTrafficQuota, now time.Time, suggest bool) (quotaView, error) {
	v := quotaView{NodeID: m.NodeID, Revision: domain.Revision(m.Revision), Interfaces: []string{}}
	if suggest {
		names, err := q.RecentTrafficInterfaces(ctx, dbgen.RecentTrafficInterfacesParams{NodeID: m.NodeID, Slot: control.TrafficSlot(now) - retentionMinutes})
		if err != nil {
			return v, err
		}
		v.Interfaces = append(v.Interfaces, names...)
	}
	if m.LimitBytes == 0 {
		return v, nil
	}
	v.Policy = &quotaPolicy{
		Interface: m.InterfaceName, Direction: m.Direction, LimitBytes: strconv.FormatInt(m.LimitBytes, 10),
		WarnPercent: m.WarnPercent, ResetDay: m.ResetDay, UTCOffset: &m.UtcOffset,
	}
	usage, err := quotaUsageAt(ctx, q, m, now)
	v.Usage = usage
	return v, err
}
