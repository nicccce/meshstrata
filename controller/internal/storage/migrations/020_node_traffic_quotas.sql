-- A disabled monitor keeps its revision so stale editors cannot recreate it.
CREATE TABLE node_traffic_quotas (
    node_id TEXT PRIMARY KEY REFERENCES nodes(id),
    revision INTEGER NOT NULL CHECK (revision BETWEEN 1 AND 9007199254740991),
    interface_name TEXT NOT NULL,
    direction TEXT NOT NULL CHECK (direction IN ('both','rx','tx')),
    limit_bytes INTEGER NOT NULL CHECK (limit_bytes >= 0),
    warn_percent INTEGER NOT NULL CHECK (warn_percent BETWEEN 1 AND 99),
    reset_day INTEGER NOT NULL CHECK (reset_day BETWEEN 1 AND 31),
    utc_offset INTEGER NOT NULL CHECK (utc_offset BETWEEN -12 AND 14),
    baseline_slot INTEGER NOT NULL DEFAULT 0 CHECK (baseline_slot >= 0),
    baseline_bytes INTEGER NOT NULL DEFAULT 0 CHECK (baseline_bytes >= 0),
    CHECK ((limit_bytes = 0) = (interface_name = ''))
) WITHOUT ROWID;

-- Calendar-month archives cannot be split across custom billing boundaries.
-- Keep only the last 33 days of expired node samples, at whole-hour precision.
-- Each counter is bounded by 60 * 2^50 bytes per hour.
CREATE TABLE node_traffic_hours (
    node_id TEXT NOT NULL REFERENCES nodes(id),
    interface_name TEXT NOT NULL,
    start_slot INTEGER NOT NULL,
    received INTEGER NOT NULL,
    transmitted INTEGER NOT NULL,
    observed_slots INTEGER NOT NULL,
    last_observed_slot INTEGER NOT NULL,
    PRIMARY KEY (node_id, interface_name, start_slot)
) WITHOUT ROWID;
CREATE INDEX node_traffic_hours_expiry ON node_traffic_hours(start_slot);
CREATE INDEX node_traffic_samples_window ON b16_traffic_samples(node_id, interface_name, slot) WHERE kind = 'node';

CREATE TRIGGER archive_node_traffic_hour BEFORE DELETE ON b16_traffic_reports
BEGIN
    INSERT INTO node_traffic_hours
    -- Split the hour at an operator's reading. The next minute is the first
    -- delta to add to it. A later reading always supersedes earlier splits.
    SELECT s.node_id, s.interface_name, max(((s.slot - 1) / 60) * 60, coalesce(q.baseline_slot, 0)),
           s.received, s.transmitted, 1, s.slot
    FROM b16_traffic_samples s
    LEFT JOIN node_traffic_quotas q ON q.node_id = s.node_id AND q.interface_name = s.interface_name AND q.baseline_slot < s.slot
    WHERE s.slot = OLD.slot AND s.node_id = OLD.node_id AND s.kind = 'node' AND s.observed = 1
    ON CONFLICT (node_id, interface_name, start_slot) DO UPDATE SET
        received = received + excluded.received,
        transmitted = transmitted + excluded.transmitted,
        observed_slots = observed_slots + 1,
        last_observed_slot = max(last_observed_slot, excluded.last_observed_slot);
    DELETE FROM node_traffic_hours WHERE start_slot < OLD.slot - 33 * 1440;
END;
