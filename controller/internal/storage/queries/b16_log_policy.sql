-- name: B16LogMetadata :one
SELECT configured, debug_until FROM b16_log_policy WHERE id=1;
-- name: B16SaveLogPolicy :execrows
UPDATE settings SET revision=revision+1,log_level=?,log_file_bytes=?,log_files=?,log_total_bytes=?,log_retention_seconds=? WHERE id=1 AND revision=? AND revision<9007199254740991;
-- name: B16BumpLogRevision :execrows
UPDATE settings SET revision=revision+1 WHERE id=1 AND revision=? AND revision<9007199254740991;
-- name: B16SaveLogMetadata :exec
UPDATE b16_log_policy SET configured=?,debug_until=? WHERE id=1;
-- name: B16LogRequest :one
SELECT fingerprint,operation_revision FROM b16_log_requests WHERE request_key=?;
-- name: B16InsertLogRequest :exec
INSERT INTO b16_log_requests(request_key,fingerprint,operation_revision,created_at) VALUES(?,?,?,?);
-- name: B16PruneLogRequests :exec
DELETE FROM b16_log_requests WHERE request_key NOT IN (SELECT request_key FROM b16_log_requests ORDER BY created_at DESC,request_key DESC LIMIT 1023);
