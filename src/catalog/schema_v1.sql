CREATE TABLE extraction_run (
    run_id TEXT PRIMARY KEY NOT NULL,
    schema_version TEXT NOT NULL,
    model TEXT NOT NULL,
    fingerprint TEXT NOT NULL,
    ontology_version TEXT NOT NULL
);
CREATE TABLE source_post (
    post_id TEXT PRIMARY KEY NOT NULL,
    platform TEXT NOT NULL,
    external_id TEXT NOT NULL,
    permalink TEXT,
    author TEXT,
    UNIQUE (platform, external_id)
);
CREATE TABLE source_content (
    content_id TEXT PRIMARY KEY NOT NULL,
    post_id TEXT NOT NULL REFERENCES source_post(post_id),
    locator TEXT NOT NULL,
    revision_hash TEXT NOT NULL,
    author TEXT,
    title TEXT,
    text TEXT NOT NULL,
    UNIQUE (post_id, locator, revision_hash)
);
CREATE TABLE archive_record (
    archive_id TEXT PRIMARY KEY NOT NULL,
    content_id TEXT REFERENCES source_content(content_id),
    source_record_id TEXT,
    link_method TEXT,
    original_link TEXT,
    product_label TEXT,
    reviewer TEXT,
    review_date TEXT,
    raw_score TEXT,
    raw_record TEXT NOT NULL
);
CREATE INDEX archive_record_content ON archive_record(content_id);
CREATE TABLE extraction (
    extraction_id TEXT PRIMARY KEY NOT NULL,
    content_id TEXT NOT NULL REFERENCES source_content(content_id),
    source_record_id TEXT NOT NULL,
    reviewer TEXT,
    source_hash TEXT NOT NULL,
    model TEXT NOT NULL,
    fingerprint TEXT NOT NULL,
    schema_version TEXT NOT NULL
);
CREATE INDEX extraction_content ON extraction(content_id);
CREATE TABLE run_item (
    run_id TEXT NOT NULL REFERENCES extraction_run(run_id),
    source_record_id TEXT NOT NULL,
    extraction_id TEXT REFERENCES extraction(extraction_id),
    status TEXT NOT NULL,
    PRIMARY KEY (run_id, source_record_id)
);
CREATE INDEX run_item_extraction ON run_item(extraction_id);
CREATE TABLE extraction_unit (
    unit_id TEXT PRIMARY KEY NOT NULL,
    extraction_id TEXT NOT NULL REFERENCES extraction(extraction_id),
    ordinal INTEGER NOT NULL CHECK (ordinal >= 0),
    product_label TEXT NOT NULL,
    attribution TEXT NOT NULL CHECK (attribution IN ('clear', 'needs_review')),
    sections TEXT NOT NULL,
    raw_claims TEXT NOT NULL,
    UNIQUE (extraction_id, ordinal)
);
CREATE TABLE staged_evidence (
    evidence_id TEXT PRIMARY KEY NOT NULL,
    unit_id TEXT NOT NULL REFERENCES extraction_unit(unit_id),
    ontology_version TEXT NOT NULL,
    raw_evidence TEXT NOT NULL
);
CREATE INDEX staged_evidence_unit ON staged_evidence(unit_id);
CREATE TABLE import_rejection (
    run_id TEXT NOT NULL REFERENCES extraction_run(run_id),
    record_kind TEXT NOT NULL,
    record_id TEXT NOT NULL,
    reason TEXT NOT NULL,
    PRIMARY KEY (run_id, record_kind, record_id, reason)
);
