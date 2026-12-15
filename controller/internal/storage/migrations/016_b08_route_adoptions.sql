ALTER TABLE subscription_entries ADD COLUMN staged INTEGER NOT NULL DEFAULT 0 CHECK (staged IN (0,1));
DROP INDEX b08_current_route;
CREATE UNIQUE INDEX b08_current_route ON subscription_entries(subscription_id, route_id)
WHERE revoked_at IS NULL AND staged = 0;
CREATE UNIQUE INDEX b08_staged_route ON subscription_entries(subscription_id, route_id)
WHERE revoked_at IS NULL AND staged = 1;

CREATE TABLE b08_route_adoptions (
    subscription_id TEXT NOT NULL,
    revision INTEGER NOT NULL,
    from_revision INTEGER NOT NULL CHECK (from_revision < revision),
    old_intent_id TEXT NOT NULL,
    new_intent_id TEXT NOT NULL UNIQUE CHECK (new_intent_id != old_intent_id),
    state TEXT NOT NULL DEFAULT 'pending' CHECK (state IN ('pending','confirmed','failed')),
    PRIMARY KEY (subscription_id, revision),
    FOREIGN KEY (subscription_id, revision) REFERENCES b08_revisions(subscription_id, revision),
    FOREIGN KEY (subscription_id, from_revision) REFERENCES b08_revisions(subscription_id, revision),
    FOREIGN KEY (subscription_id, old_intent_id) REFERENCES b08_intents(subscription_id, id),
    FOREIGN KEY (subscription_id, new_intent_id) REFERENCES b08_intents(subscription_id, id)
);
CREATE UNIQUE INDEX b08_pending_route_adoption ON b08_route_adoptions(subscription_id)
WHERE state = 'pending';
