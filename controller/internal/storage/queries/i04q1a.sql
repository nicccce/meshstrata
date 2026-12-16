-- name: SetupPlan :one
SELECT * FROM i04_setup_plans WHERE id=? AND node_id=?;
-- name: SetupLatestPlan :one
SELECT * FROM i04_setup_plans WHERE node_id=? ORDER BY rowid DESC LIMIT 1;
-- name: SetupPlanMutation :one
SELECT * FROM i04_setup_plans WHERE node_id=? AND idem_key=?;
-- name: SetupPutPlan :exec
INSERT INTO i04_setup_plans(id,node_id,node_revision,digest,expires_at,plan,idem_key,request_digest) VALUES(?,?,?,?,?,?,?,?);
-- name: SetupReport :one
SELECT * FROM i04_setup_reports WHERE plan_id=?;
-- name: SetupPutReport :exec
INSERT INTO i04_setup_reports(plan_id,node_id,report_id,digest,report) VALUES(?,?,?,?,?);
-- name: SetupApplied :one
SELECT node_revision FROM i04_setup_applied WHERE plan_id=?;
-- name: SetupPutApplied :exec
INSERT INTO i04_setup_applied(plan_id,node_revision) VALUES(?,?);
-- name: SetupPublishedRevisions :one
SELECT count(*) FROM b04_artifacts WHERE node_id=sqlc.arg(node_id) AND format=2
AND target_revision>sqlc.arg(applied_revision) AND target_revision<=sqlc.arg(current_revision);
-- name: SetupInterfaces :many
SELECT * FROM i03_node_interfaces WHERE node_id=? ORDER BY name,address LIMIT 512;
-- name: SetupLatestDNSRevision :one
SELECT CAST(coalesce(max(revision),0) AS INTEGER) AS revision FROM node_dns_revisions WHERE node_id=?;
-- name: SetupLastAppliedPlan :one
SELECT p.plan FROM i04_setup_plans p JOIN i04_setup_applied a ON a.plan_id=p.id
WHERE p.node_id=? ORDER BY a.node_revision DESC LIMIT 1;
