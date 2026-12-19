-- Expand protocol checks without renaming foreign-key targets. The runner
-- checks all foreign keys before committing this transaction.

CREATE TABLE saved_node_protocol_defaults AS SELECT * FROM node_protocol_defaults;
DROP TABLE node_protocol_defaults;
CREATE TABLE node_protocol_defaults (
    node_id TEXT NOT NULL REFERENCES nodes(id),
    protocol TEXT NOT NULL CHECK (protocol IN ('ss2022','trojan','vless','hysteria2','tuic','anytls')),
    enabled INTEGER NOT NULL CHECK (enabled IN (0,1)),
    listen_address TEXT NOT NULL,
    preferred_port INTEGER CHECK (preferred_port BETWEEN 1 AND 65535),
    outer_transport TEXT NOT NULL CHECK (outer_transport IN ('tcp','udp','tcp_udp')),
    PRIMARY KEY (node_id, protocol)
);
INSERT INTO node_protocol_defaults SELECT * FROM saved_node_protocol_defaults;
DROP TABLE saved_node_protocol_defaults;

CREATE TABLE saved_node_port_pools AS SELECT * FROM node_port_pools;
DROP TABLE node_port_pools;
CREATE TABLE node_port_pools (
    node_id TEXT NOT NULL REFERENCES nodes(id),
    protocol TEXT NOT NULL CHECK (protocol IN ('all','ss2022','trojan','vless','hysteria2','tuic','anytls','relay')),
    start_port INTEGER NOT NULL CHECK (start_port BETWEEN 1 AND 65535),
    end_port INTEGER NOT NULL CHECK (end_port BETWEEN start_port AND 65535),
    PRIMARY KEY (node_id, protocol, start_port)
);
INSERT INTO node_port_pools SELECT * FROM saved_node_port_pools;
DROP TABLE saved_node_port_pools;

CREATE TABLE saved_listeners AS SELECT * FROM listeners;
DROP TABLE listeners;
CREATE TABLE listeners (
    id TEXT PRIMARY KEY NOT NULL,
    node_id TEXT NOT NULL REFERENCES nodes(id),
    name TEXT NOT NULL,
    revision INTEGER NOT NULL CHECK (revision > 0),
    protocol TEXT NOT NULL CHECK (protocol IN ('ss2022','trojan','vless','hysteria2','tuic','anytls')),
    listen_address TEXT NOT NULL,
    listen_port INTEGER NOT NULL CHECK (listen_port BETWEEN 1 AND 65535),
    outer_transport TEXT NOT NULL CHECK (outer_transport IN ('tcp','udp','tcp_udp')),
    business_udp TEXT NOT NULL DEFAULT 'not_checked' CHECK (business_udp IN ('not_checked','verified','failed','incomplete')),
    credential_ref TEXT NOT NULL REFERENCES credentials(id),
    config_digest TEXT NOT NULL CHECK (length(config_digest) = 64),
    dns_revision INTEGER NOT NULL,
    cleanup_state TEXT NOT NULL DEFAULT 'none' CHECK (cleanup_state IN ('none','pending','confirmed')),
    updated_at TEXT NOT NULL,
    UNIQUE (id, node_id),
    FOREIGN KEY (node_id, dns_revision) REFERENCES node_dns_revisions(node_id, revision)
);
INSERT INTO listeners SELECT * FROM saved_listeners;
DROP TABLE saved_listeners;

CREATE TABLE saved_i03_node_sockets AS SELECT * FROM i03_node_sockets;
DROP TABLE i03_node_sockets;
CREATE TABLE i03_node_sockets (
 node_id TEXT NOT NULL REFERENCES i03_node_inventory(node_id),
 config_id TEXT NOT NULL,
 config_revision INTEGER NOT NULL CHECK(config_revision>0),
 config_digest TEXT NOT NULL CHECK(length(config_digest)=64),
 spec BLOB NOT NULL,
 protocol TEXT NOT NULL CHECK(protocol IN ('ss2022','trojan','vless','hysteria2','tuic','anytls')),
 business_udp TEXT NOT NULL CHECK(business_udp IN ('not_checked','verified','failed')),
 pool_first INTEGER NOT NULL CHECK(pool_first BETWEEN 0 AND 65535),
 pool_last INTEGER NOT NULL CHECK(pool_last BETWEEN pool_first AND 65535),
 PRIMARY KEY(node_id,config_id,config_revision)
);
INSERT INTO i03_node_sockets SELECT * FROM saved_i03_node_sockets;
DROP TABLE saved_i03_node_sockets;
