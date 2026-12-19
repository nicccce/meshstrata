-- name: GetTrafficQuota :one
SELECT * FROM node_traffic_quotas WHERE node_id = ?;

-- name: SaveTrafficQuota :exec
INSERT INTO node_traffic_quotas (node_id, revision, interface_name, direction, limit_bytes, warn_percent, reset_day, utc_offset, baseline_slot, baseline_bytes)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
ON CONFLICT (node_id) DO UPDATE SET
    revision = excluded.revision, interface_name = excluded.interface_name, direction = excluded.direction,
    limit_bytes = excluded.limit_bytes, warn_percent = excluded.warn_percent,
    reset_day = excluded.reset_day, utc_offset = excluded.utc_offset,
    baseline_slot = excluded.baseline_slot, baseline_bytes = excluded.baseline_bytes;

-- name: RecentTrafficInterfaces :many
SELECT DISTINCT interface_name FROM b16_traffic_samples
WHERE kind = 'node' AND node_id = ? AND slot > ?
ORDER BY interface_name LIMIT 128;

-- name: TrafficQuotaUsage :many
-- Minutes are either live or archived. Use exactly one archive, with UTC+8
-- calendar months preserving the full pre-upgrade history where possible.
SELECT CAST(sum(s.received >> 32) AS INTEGER) AS rx_high,
       CAST(sum(s.received & 4294967295) AS INTEGER) AS rx_low,
       CAST(sum(s.transmitted >> 32) AS INTEGER) AS tx_high,
       CAST(sum(s.transmitted & 4294967295) AS INTEGER) AS tx_low,
       CAST(count(*) AS INTEGER) AS samples, CAST(max(s.slot) AS INTEGER) AS last_slot
FROM b16_traffic_samples s
WHERE s.kind = 'node' AND s.node_id = sqlc.arg(node_id) AND s.interface_name = sqlc.arg(interface_name)
  AND s.slot > sqlc.arg(start_slot) AND s.slot <= sqlc.arg(end_slot) AND s.observed = 1
GROUP BY s.node_id
UNION ALL
SELECT m.received_high, m.received_low, m.transmitted_high, m.transmitted_low,
       m.observed_slots, coalesce((SELECT max(h.last_observed_slot) FROM node_traffic_hours h
           WHERE h.node_id = m.node_id AND h.interface_name = m.interface_name AND h.start_slot >= m.month_slot
             AND h.last_observed_slot <= sqlc.arg(end_slot)), 0)
FROM b16_traffic_monthly m
WHERE CAST(sqlc.arg(calendar_month) AS INTEGER) = 1 AND m.kind = 'node' AND m.node_id = sqlc.arg(node_id)
  AND m.interface_name = sqlc.arg(interface_name) AND m.month_slot = sqlc.arg(start_slot)
  AND m.last_slot <= sqlc.arg(end_slot)
UNION ALL
SELECT sum(h.received >> 32), sum(h.received & 4294967295),
       sum(h.transmitted >> 32), sum(h.transmitted & 4294967295),
       sum(h.observed_slots), max(h.last_observed_slot)
FROM node_traffic_hours h
WHERE CAST(sqlc.arg(calendar_month) AS INTEGER) = 0 AND h.node_id = sqlc.arg(node_id)
  AND h.interface_name = sqlc.arg(interface_name) AND h.start_slot >= sqlc.arg(start_slot)
  AND h.last_observed_slot <= sqlc.arg(end_slot)
GROUP BY h.node_id;
