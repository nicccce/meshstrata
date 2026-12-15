-- name: B16InsertTrafficReport :execrows
INSERT INTO b16_traffic_reports (slot, node_id) VALUES (?, ?) ON CONFLICT (slot, node_id) DO NOTHING;

-- name: B16InsertTrafficSample :exec
INSERT INTO b16_traffic_samples (slot, node_id, kind, subject_id, interface_name, received, transmitted, observed, expected)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);

-- name: B16PruneTrafficReports :exec
DELETE FROM b16_traffic_reports WHERE (b16_traffic_reports.slot, b16_traffic_reports.node_id) IN (
    SELECT expired.slot, expired.node_id FROM b16_traffic_reports expired
    WHERE expired.slot <= sqlc.arg(cutoff_slot) ORDER BY expired.slot, expired.node_id LIMIT 512
);

-- name: B16TrafficEntryScope :many
SELECT subscription_id, route_id, entry_key, identity_key, generation, adopted_at
FROM b16_traffic_confirmed_entries
WHERE node_id = sqlc.arg(node_id) AND expires_at > sqlc.arg(now);

-- name: B16TrafficExpectedPeers :many
SELECT DISTINCT node_id,
       CAST(CASE WHEN sqlc.arg(kind) = 'subscription' THEN subscription_id ELSE route_id END AS TEXT) AS subject_id
FROM b16_traffic_confirmed_entries
WHERE expires_at > sqlc.arg(now);

-- name: B16TrafficSubjects :many
SELECT id, name, CAST(removed_at IS NULL AS INTEGER) AS active FROM nodes WHERE sqlc.arg(kind) = 'node'
UNION ALL
SELECT id, name, CAST(revoked_at IS NULL AS INTEGER) AS active FROM subscriptions WHERE sqlc.arg(kind) = 'subscription'
UNION ALL
SELECT r.id, r.name, CAST(NOT EXISTS(SELECT 1 FROM i03c_archives a WHERE a.kind = 'route' AND a.id = r.id) AS INTEGER) AS active
FROM routes r WHERE sqlc.arg(kind) = 'route';

-- name: B16TrafficWindow :many
-- Sum the two halves separately to keep SQLite's signed SUM in range.
SELECT s.node_id, s.subject_id, s.interface_name,
       CAST(sum(s.received >> 32) AS INTEGER) AS received_high,
       CAST(sum(s.received & 4294967295) AS INTEGER) AS received_low,
       CAST(sum(s.transmitted >> 32) AS INTEGER) AS transmitted_high,
       CAST(sum(s.transmitted & 4294967295) AS INTEGER) AS transmitted_low,
       CAST(sum(CASE WHEN s.observed > 0 THEN 1 ELSE 0 END) AS INTEGER) AS observed_slots,
       CAST(sum(CASE WHEN s.observed = s.expected THEN 1 ELSE 0 END) AS INTEGER) AS complete_slots,
       CAST(coalesce(min(CASE WHEN s.observed > 0 THEN s.slot END), 0) AS INTEGER) AS first_observed_slot
FROM b16_traffic_samples s
WHERE s.kind = sqlc.arg(kind) AND s.slot > sqlc.arg(start_slot) AND s.slot <= sqlc.arg(end_slot)
GROUP BY s.node_id, s.subject_id, s.interface_name
UNION ALL
SELECT m.node_id, m.subject_id, m.interface_name,
       m.received_high, m.received_low, m.transmitted_high, m.transmitted_low,
       m.observed_slots, m.complete_slots, coalesce(m.first_observed_slot, 0)
FROM b16_traffic_monthly m
WHERE CAST(sqlc.arg(include_monthly) AS INTEGER) = 1 AND m.kind = sqlc.arg(kind)
  AND m.month_slot >= sqlc.arg(start_slot) AND m.last_slot <= sqlc.arg(end_slot);
