-- name: ScriptList :many
SELECT j.id, j.revision, j.name, j.language, j.node_id, j.sync_quota, j.network,
       j.interval_minutes, j.timeout_seconds, j.enabled, j.next_at, j.has_secret,
       CAST(coalesce(r.state,'') AS TEXT) AS last_state, CAST(coalesce(r.started_at,0) AS INTEGER) AS last_at,
       CAST(coalesce(r.report_status,'') AS TEXT) AS last_status
FROM script_jobs j LEFT JOIN script_runs r ON r.seq=(SELECT max(s.seq) FROM script_runs s WHERE s.job_id=j.id)
ORDER BY j.name, j.id;

-- name: ScriptGet :one
SELECT * FROM script_jobs WHERE id=?;

-- name: ScriptCount :one
SELECT count(*) FROM script_jobs;

-- name: ScriptSave :exec
INSERT INTO script_jobs (id,revision,name,language,node_id,sync_quota,network,interval_minutes,timeout_seconds,enabled,next_at,key_id,payload,has_secret)
VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
ON CONFLICT(id) DO UPDATE SET revision=excluded.revision,name=excluded.name,language=excluded.language,
    node_id=excluded.node_id,sync_quota=excluded.sync_quota,network=excluded.network,
    interval_minutes=excluded.interval_minutes,timeout_seconds=excluded.timeout_seconds,enabled=excluded.enabled,
    next_at=excluded.next_at,key_id=excluded.key_id,payload=excluded.payload,has_secret=excluded.has_secret;

-- name: ScriptDelete :exec
DELETE FROM script_jobs WHERE id=?;

-- name: ScriptRuns :many
SELECT * FROM script_runs WHERE job_id=? ORDER BY seq DESC LIMIT 20;

-- name: ScriptActive :one
SELECT id,state FROM script_runs WHERE job_id=? AND state IN ('queued','running');

-- name: ScriptEnqueue :exec
INSERT INTO script_runs (id,job_id,revision,trigger_kind,state,started_at) VALUES (?,?,?,?,'queued',?);

-- name: ScriptNext :one
SELECT * FROM script_runs WHERE state='queued' ORDER BY seq LIMIT 1;

-- name: ScriptDue :one
SELECT id,revision FROM script_jobs j WHERE enabled=1 AND next_at<=?
AND NOT EXISTS(SELECT 1 FROM script_runs r WHERE r.job_id=j.id AND r.state IN ('queued','running'))
ORDER BY next_at,id LIMIT 1;

-- name: ScriptStart :exec
UPDATE script_runs SET state='running',started_at=? WHERE id=? AND state='queued';

-- name: ScriptFinish :execrows
UPDATE script_runs SET state=?,finished_at=?,exit_code=?,stdout=?,stderr=?,truncated=?,issue=?,synced=?,report_status=?
WHERE id=? AND state IN ('running','queued');

-- name: ScriptReschedule :exec
UPDATE script_jobs SET next_at=? WHERE id=? AND enabled=1;

-- name: ScriptPause :exec
UPDATE script_jobs SET enabled=0,next_at=0,revision=revision+1 WHERE id=? AND enabled=1;

-- name: ScriptPrune :exec
DELETE FROM script_runs WHERE script_runs.job_id=sqlc.arg(job_id) AND script_runs.seq NOT IN
    (SELECT r.seq FROM script_runs r WHERE r.job_id=sqlc.arg(job_id) ORDER BY r.seq DESC LIMIT 20);

-- name: ScriptDisarmInterrupted :exec
UPDATE script_jobs SET enabled=0,next_at=0,revision=revision+1 WHERE enabled=1 AND id IN
(SELECT job_id FROM script_runs WHERE state IN ('queued','running'));

-- name: ScriptRecover :exec
UPDATE script_runs SET state='interrupted',finished_at=? WHERE state IN ('queued','running');
