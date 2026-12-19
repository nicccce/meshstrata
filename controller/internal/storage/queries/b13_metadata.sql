-- name: B13GetMetadata :one
SELECT * FROM b13_node_metadata WHERE node_id=?;
-- name: B13InitMetadata :exec
INSERT INTO b13_node_metadata(node_id,updated_at) VALUES(?,?) ON CONFLICT(node_id) DO NOTHING;
-- name: B13UpdateMetadata :execrows
UPDATE b13_node_metadata SET revision=revision+1,regulation=?,updated_at=?
WHERE node_id=? AND revision=? AND revision<9007199254740991;
-- name: B13SetManualLocation :execrows
UPDATE nodes SET country=?,city=?,manual_location=1 WHERE id=? AND removed_at IS NULL;
-- name: B13SetNodeName :execrows
UPDATE nodes SET name=?,updated_at=? WHERE id=? AND removed_at IS NULL;
-- name: B13Tags :many
SELECT tag FROM b13_node_tags WHERE node_id=? ORDER BY position;
-- name: B13ClearTags :exec
DELETE FROM b13_node_tags WHERE node_id=?;
-- name: B13InsertTag :exec
INSERT INTO b13_node_tags(node_id,position,tag) VALUES(?,?,?);
