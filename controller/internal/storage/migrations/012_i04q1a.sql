-- I04-Q1-A: immutable public setup plans/reports; no enrollment or private material.
CREATE TABLE i04_setup_plans (
 id TEXT PRIMARY KEY,
 node_id TEXT NOT NULL REFERENCES nodes(id),
 node_revision INTEGER NOT NULL CHECK(node_revision > 0),
 digest TEXT NOT NULL CHECK(length(digest)=64),
 expires_at TEXT NOT NULL,
 plan BLOB NOT NULL,
 idem_key TEXT NOT NULL,
 request_digest TEXT NOT NULL,
 UNIQUE(node_id,idem_key)
);
CREATE INDEX i04_setup_node ON i04_setup_plans(node_id);
CREATE TABLE i04_setup_reports (
 plan_id TEXT PRIMARY KEY REFERENCES i04_setup_plans(id),
 node_id TEXT NOT NULL REFERENCES nodes(id),
 report_id TEXT NOT NULL UNIQUE,
 digest TEXT NOT NULL CHECK(length(digest)=64),
 report BLOB NOT NULL
);
CREATE TABLE i04_setup_applied (
 plan_id TEXT PRIMARY KEY REFERENCES i04_setup_plans(id),
 node_revision INTEGER NOT NULL CHECK(node_revision>0)
);
