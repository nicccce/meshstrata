CREATE TABLE script_jobs (
    id TEXT PRIMARY KEY NOT NULL,
    revision INTEGER NOT NULL CHECK (revision BETWEEN 1 AND 9007199254740991),
    name TEXT NOT NULL,
    language TEXT NOT NULL CHECK (language IN ('python', 'shell')),
    node_id TEXT REFERENCES nodes(id),
    sync_quota INTEGER NOT NULL CHECK (sync_quota IN (0,1) AND (sync_quota = 0 OR node_id IS NOT NULL)),
    network INTEGER NOT NULL CHECK (network IN (0,1)),
    interval_minutes INTEGER NOT NULL CHECK (interval_minutes BETWEEN 1 AND 10080),
    timeout_seconds INTEGER NOT NULL CHECK (timeout_seconds BETWEEN 1 AND 300),
    enabled INTEGER NOT NULL CHECK (enabled IN (0,1)),
    next_at INTEGER NOT NULL,
    key_id TEXT NOT NULL,
    payload BLOB NOT NULL,
    has_secret INTEGER NOT NULL CHECK (has_secret IN (0,1))
);
CREATE TABLE script_runs (
    seq INTEGER PRIMARY KEY,
    id TEXT NOT NULL UNIQUE,
    job_id TEXT NOT NULL REFERENCES script_jobs(id) ON DELETE CASCADE,
    revision INTEGER NOT NULL,
    trigger_kind TEXT NOT NULL CHECK (trigger_kind IN ('manual','scheduled')),
    state TEXT NOT NULL CHECK (state IN ('queued','running','success','failed','timeout','interrupted','cancelled')),
    started_at INTEGER NOT NULL,
    finished_at INTEGER NOT NULL DEFAULT 0,
    exit_code INTEGER,
    stdout TEXT NOT NULL DEFAULT '',
    stderr TEXT NOT NULL DEFAULT '',
    report_status TEXT NOT NULL DEFAULT '' CHECK (report_status IN ('','ok','warning','error')),
    truncated INTEGER NOT NULL DEFAULT 0,
    issue TEXT NOT NULL DEFAULT '',
    synced INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX script_history ON script_runs(job_id, seq DESC);
CREATE UNIQUE INDEX script_one_active ON script_runs(job_id) WHERE state IN ('queued','running');

-- Removing a node also disarms any jobs bound to its identity.
CREATE TRIGGER disarm_node_scripts AFTER UPDATE OF removed_at ON nodes
WHEN NEW.removed_at IS NOT NULL AND OLD.removed_at IS NULL
BEGIN
    UPDATE script_jobs SET enabled=0, next_at=0, revision=revision+1 WHERE node_id=NEW.id;
    UPDATE script_runs SET state='cancelled', finished_at=unixepoch()*1000, issue='node_removed'
    WHERE state='queued' AND job_id IN (SELECT id FROM script_jobs WHERE node_id=NEW.id);
END;
