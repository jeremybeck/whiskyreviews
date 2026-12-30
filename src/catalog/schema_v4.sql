CREATE TABLE expression_redirect (
    source_id TEXT PRIMARY KEY NOT NULL REFERENCES expression(expression_id),
    target_id TEXT NOT NULL REFERENCES expression(expression_id),
    CHECK (source_id <> target_id)
);
CREATE TABLE catalog_checkpoint (
    singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
    sequence INTEGER NOT NULL,
    entry_hash TEXT NOT NULL,
    state_hash TEXT NOT NULL
);
CREATE TABLE dirty_expression (
    expression_id TEXT PRIMARY KEY NOT NULL REFERENCES expression(expression_id)
);
