-- name: B08RouteAdoption :one
SELECT * FROM b08_route_adoptions WHERE subscription_id = ? AND revision = ?;

-- name: B08RouteAdoptionByIntent :one
SELECT * FROM b08_route_adoptions WHERE new_intent_id = ?;

-- name: B08LatestRouteAdoption :one
SELECT * FROM b08_route_adoptions WHERE subscription_id = ? ORDER BY revision DESC LIMIT 1;

-- name: B08PendingRouteAdoption :one
SELECT * FROM b08_route_adoptions WHERE subscription_id = ? AND state = 'pending';

-- name: B08InsertRouteAdoption :exec
INSERT INTO b08_route_adoptions (subscription_id, revision, from_revision, old_intent_id, new_intent_id)
VALUES (?, ?, ?, ?, ?);

-- name: B08FinishRouteAdoption :execrows
UPDATE b08_route_adoptions SET state = sqlc.arg(state), confirmed_at = sqlc.narg(confirmed_at)
WHERE subscription_id = sqlc.arg(subscription_id) AND revision = sqlc.arg(revision) AND state = 'pending';

-- name: B08RestoreDesired :execrows
UPDATE b08_heads SET desired_revision = sqlc.arg(from_revision)
WHERE subscription_id = sqlc.arg(subscription_id) AND desired_revision = sqlc.arg(candidate_revision)
  AND confirmed_revision = sqlc.arg(from_revision);

-- name: B08EntryByID :one
SELECT * FROM subscription_entries WHERE id = ?;

-- name: B08InsertStagedEntry :exec
INSERT INTO subscription_entries (id, subscription_id, route_id, position, listener_id, expires_at, revocation_epoch, staged)
VALUES (?, ?, ?, ?, ?, ?, ?, 1);

-- name: B08PromoteStagedEntry :execrows
UPDATE subscription_entries SET staged = 0
WHERE id = sqlc.arg(id) AND subscription_id = sqlc.arg(subscription_id) AND staged = 1 AND revoked_at IS NULL;
