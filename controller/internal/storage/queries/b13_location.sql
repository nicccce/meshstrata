-- name: B13LocationSettings :one
SELECT * FROM b13_location_settings WHERE id=1;
-- name: B13SaveLocationSettings :execrows
UPDATE b13_location_settings SET revision=revision+1,enabled=?,credential_ref=?,updated_at=? WHERE id=1 AND revision=? AND revision<9007199254740991;
-- name: B13Location :one
SELECT * FROM b13_node_location WHERE node_id=?;
-- name: B13SaveLocation :exec
INSERT INTO b13_node_location(node_id,ip,metadata_revision,settings_revision,state,error_code,requested_at,finished_at,expires_at) VALUES(?,?,?,?,?,?,?,?,?)
ON CONFLICT(node_id) DO UPDATE SET ip=excluded.ip,metadata_revision=excluded.metadata_revision,settings_revision=excluded.settings_revision,state=excluded.state,error_code=excluded.error_code,requested_at=excluded.requested_at,finished_at=excluded.finished_at,expires_at=excluded.expires_at;
-- name: B13LocationCache :one
SELECT * FROM b13_location_cache WHERE ip=?;
-- name: B13SaveLocationCache :exec
INSERT INTO b13_location_cache(ip,country,city,fetched_at,expires_at) VALUES(?,?,?,?,?) ON CONFLICT(ip) DO UPDATE SET country=excluded.country,city=excluded.city,fetched_at=excluded.fetched_at,expires_at=excluded.expires_at;
-- name: B13SetAutoLocation :execrows
UPDATE nodes SET country=?,city=? WHERE id=? AND manual_location=0 AND removed_at IS NULL;
-- name: B13ObserveSource :exec
UPDATE nodes SET observed_source_ip=? WHERE id=? AND removed_at IS NULL;
