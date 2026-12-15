ALTER TABLE b08_route_adoptions ADD COLUMN confirmed_at TEXT;

CREATE TABLE b16_traffic_reports (
    slot INTEGER NOT NULL CHECK (slot > 0),
    node_id TEXT NOT NULL REFERENCES nodes(id),
    PRIMARY KEY (slot, node_id)
) WITHOUT ROWID;

CREATE TABLE b16_traffic_samples (
    slot INTEGER NOT NULL,
    node_id TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('node','subscription','route')),
    subject_id TEXT NOT NULL,
    interface_name TEXT NOT NULL DEFAULT '',
    received INTEGER NOT NULL CHECK (received >= 0),
    transmitted INTEGER NOT NULL CHECK (transmitted >= 0),
    observed INTEGER NOT NULL CHECK (observed >= 0),
    expected INTEGER NOT NULL CHECK (expected > 0 AND observed <= expected),
    PRIMARY KEY (slot, node_id, kind, subject_id, interface_name),
    FOREIGN KEY (slot, node_id) REFERENCES b16_traffic_reports(slot, node_id) ON DELETE CASCADE,
    CHECK ((kind = 'node') = (interface_name <> ''))
) WITHOUT ROWID;
CREATE INDEX b16_traffic_window ON b16_traffic_samples(kind, slot);

-- Use the download's confirmed head for historical attribution. A staged
-- candidate cannot be counted until the subscription switches to its listener.
CREATE VIEW b16_traffic_confirmed_entries AS
SELECT i.subscription_id, i.route_id, i.entry_key, i.identity_key, i.generation, n.id AS node_id,
       min(i.expires_at, s.expires_at) AS expires_at, a.confirmed_at AS adopted_at
FROM b08_heads h
JOIN subscriptions s ON s.id = h.subscription_id
JOIN b08_revision_entries re ON re.subscription_id = h.subscription_id AND re.revision = h.confirmed_revision
JOIN b08_intents i ON i.id = re.intent_id AND i.subscription_id = h.subscription_id
JOIN subscription_entries e ON e.id = i.entry_id AND e.id = i.entry_key AND e.subscription_id = s.id
JOIN entry_identities ei ON ei.id = i.identity_id AND ei.id = i.identity_key AND ei.entry_id = e.id
JOIN listeners l ON l.id = i.listener_id AND l.id = e.listener_id
JOIN nodes n ON n.id = l.node_id
LEFT JOIN b08_route_adoptions a ON a.new_intent_id = i.id AND a.state = 'confirmed'
WHERE i.state = 'confirmed' AND i.task_id IS NOT NULL AND i.cleanup_state = 'none'
  AND e.staged = 0 AND e.route_id = i.route_id AND e.expires_at = i.expires_at
  AND ei.generation = i.generation AND ei.credential_ref = i.credential_ref AND ei.expires_at = i.expires_at
  AND i.revoked_at IS NULL AND e.revoked_at IS NULL AND ei.revoked_at IS NULL
  AND s.revoked_at IS NULL AND n.removed_at IS NULL;
