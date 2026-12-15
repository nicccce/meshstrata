CREATE TABLE b16_traffic_monthly (
    kind TEXT NOT NULL,
    month_slot INTEGER NOT NULL,
    node_id TEXT NOT NULL REFERENCES nodes(id),
    subject_id TEXT NOT NULL,
    interface_name TEXT NOT NULL,
    received_high INTEGER NOT NULL,
    received_low INTEGER NOT NULL,
    transmitted_high INTEGER NOT NULL,
    transmitted_low INTEGER NOT NULL,
    observed_slots INTEGER NOT NULL,
    complete_slots INTEGER NOT NULL,
    first_observed_slot INTEGER,
    last_slot INTEGER NOT NULL,
    PRIMARY KEY (kind, month_slot, node_id, subject_id, interface_name)
) WITHOUT ROWID;

-- A slot ends the measured minute. The minute ending at midnight belongs to
-- the previous month. Fold a report in the same transaction that deletes it.
CREATE TRIGGER b16_archive_traffic_report BEFORE DELETE ON b16_traffic_reports
BEGIN
    INSERT INTO b16_traffic_monthly (
        kind, month_slot, node_id, subject_id, interface_name,
        received_high, received_low, transmitted_high, transmitted_low,
        observed_slots, complete_slots, first_observed_slot, last_slot
    )
    SELECT kind, CAST(strftime('%s', (slot - 1) * 60, 'unixepoch', '+8 hours', 'start of month', '-8 hours') AS INTEGER) / 60,
           node_id, subject_id, interface_name,
           received >> 32, received & 4294967295, transmitted >> 32, transmitted & 4294967295,
           observed > 0, observed = expected, CASE WHEN observed > 0 THEN slot END, slot
    FROM b16_traffic_samples
    WHERE slot = OLD.slot AND node_id = OLD.node_id
    ON CONFLICT (kind, month_slot, node_id, subject_id, interface_name) DO UPDATE SET
        received_high = b16_traffic_monthly.received_high + excluded.received_high,
        received_low = b16_traffic_monthly.received_low + excluded.received_low,
        transmitted_high = b16_traffic_monthly.transmitted_high + excluded.transmitted_high,
        transmitted_low = b16_traffic_monthly.transmitted_low + excluded.transmitted_low,
        observed_slots = b16_traffic_monthly.observed_slots + excluded.observed_slots,
        complete_slots = b16_traffic_monthly.complete_slots + excluded.complete_slots,
        first_observed_slot = coalesce(min(b16_traffic_monthly.first_observed_slot, excluded.first_observed_slot),
                                       b16_traffic_monthly.first_observed_slot, excluded.first_observed_slot),
        last_slot = max(b16_traffic_monthly.last_slot, excluded.last_slot);
END;
