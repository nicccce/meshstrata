-- Geolocation is display metadata, independently fenced from runtime readiness.
CREATE TABLE b13_location_settings (
 id INTEGER PRIMARY KEY CHECK(id=1), revision INTEGER NOT NULL DEFAULT 1 CHECK(revision BETWEEN 1 AND 9007199254740991),
 enabled INTEGER NOT NULL DEFAULT 0 CHECK(enabled IN (0,1)), credential_ref TEXT REFERENCES credentials(id), updated_at TEXT NOT NULL
);
INSERT INTO b13_location_settings(id,updated_at) VALUES(1,'1970-01-01T00:00:00Z');
CREATE TABLE b13_location_cache (
 ip TEXT PRIMARY KEY, country TEXT NOT NULL, city TEXT NOT NULL, fetched_at TEXT NOT NULL, expires_at TEXT NOT NULL
);
CREATE TABLE b13_node_location (
 node_id TEXT PRIMARY KEY REFERENCES nodes(id), ip TEXT NOT NULL, metadata_revision INTEGER NOT NULL,
 settings_revision INTEGER NOT NULL, state TEXT NOT NULL CHECK(state IN ('queued','pending','located','failed','stale')),
 error_code TEXT NOT NULL DEFAULT '', requested_at TEXT NOT NULL, finished_at TEXT NOT NULL DEFAULT '', expires_at TEXT NOT NULL DEFAULT ''
);
