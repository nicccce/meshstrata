-- Country/city/manual_location already live on nodes. Display-only metadata
-- needs its own CAS revision: nodes.revision also fences runtime/identity.
CREATE TABLE b13_node_metadata (
    node_id TEXT PRIMARY KEY NOT NULL REFERENCES nodes(id),
    revision INTEGER NOT NULL DEFAULT 1 CHECK (revision BETWEEN 1 AND 9007199254740991),
    regulation TEXT NOT NULL DEFAULT 'unknown' CHECK (regulation IN ('unknown','strong_regulation','weak_regulation')),
    updated_at TEXT NOT NULL
);
CREATE TABLE b13_node_tags (
    node_id TEXT NOT NULL REFERENCES b13_node_metadata(node_id),
    position INTEGER NOT NULL CHECK (position BETWEEN 0 AND 15),
    tag TEXT NOT NULL CHECK (length(tag) BETWEEN 1 AND 32),
    PRIMARY KEY (node_id, position),
    UNIQUE (node_id, tag)
);
