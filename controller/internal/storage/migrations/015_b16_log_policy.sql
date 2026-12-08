-- Existing settings log columns remain authoritative only after explicit activation.
CREATE TABLE b16_log_policy (
 id INTEGER PRIMARY KEY CHECK(id=1),
 configured INTEGER NOT NULL DEFAULT 0 CHECK(configured IN(0,1)),
 debug_until TEXT
);
INSERT INTO b16_log_policy(id) VALUES(1);
CREATE TABLE b16_log_requests (
 request_key TEXT PRIMARY KEY NOT NULL,
 fingerprint TEXT NOT NULL CHECK(length(fingerprint)=64),
 operation_revision INTEGER NOT NULL,
 created_at TEXT NOT NULL
);
