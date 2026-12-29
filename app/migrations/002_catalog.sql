CREATE TABLE IF NOT EXISTS catalog_meta (
  singleton BOOLEAN PRIMARY KEY DEFAULT TRUE CHECK (singleton),
  bundle_hash TEXT NOT NULL,
  bundle_version TEXT NOT NULL,
  catalog_schema_version INTEGER NOT NULL,
  ontology_version TEXT NOT NULL,
  counts JSONB NOT NULL,
  ontology JSONB NOT NULL,
  imported_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS catalog_expression (
  expression_id TEXT PRIMARY KEY,
  display_name TEXT NOT NULL,
  name_key TEXT NOT NULL,
  age_status TEXT NOT NULL,
  age_years INTEGER,
  producer_summary TEXT NOT NULL,
  aliases JSONB NOT NULL,
  card JSONB NOT NULL,
  profile JSONB NOT NULL,
  review_count INTEGER NOT NULL CHECK (review_count >= 0)
);
CREATE INDEX IF NOT EXISTS catalog_expression_name ON catalog_expression(name_key);
CREATE TABLE IF NOT EXISTS catalog_alias (
  ordinal INTEGER PRIMARY KEY,
  alias_key TEXT NOT NULL,
  expression_id TEXT NOT NULL REFERENCES catalog_expression(expression_id),
  alias TEXT NOT NULL,
  scope_producer_id TEXT
);
CREATE INDEX IF NOT EXISTS catalog_alias_lookup ON catalog_alias(alias_key, expression_id);
CREATE TABLE IF NOT EXISTS catalog_redirect (
  kind TEXT NOT NULL CHECK (kind IN ('expression', 'release')),
  source_id TEXT NOT NULL,
  target_id TEXT NOT NULL CHECK (source_id <> target_id),
  first_seen_hash TEXT NOT NULL,
  PRIMARY KEY (kind, source_id)
);
CREATE TABLE IF NOT EXISTS catalog_known_id (
  kind TEXT NOT NULL CHECK (kind IN ('expression', 'release')),
  id TEXT NOT NULL,
  first_seen_hash TEXT NOT NULL,
  PRIMARY KEY (kind, id)
);
CREATE TABLE IF NOT EXISTS catalog_release (
  release_id TEXT PRIMARY KEY,
  expression_id TEXT NOT NULL REFERENCES catalog_expression(expression_id),
  batch TEXT,
  vintage_year INTEGER,
  bottling_year INTEGER,
  abv DOUBLE PRECISION,
  doc JSONB NOT NULL,
  UNIQUE (expression_id, release_id)
);
CREATE TABLE IF NOT EXISTS catalog_review (
  review_id TEXT PRIMARY KEY,
  expression_id TEXT NOT NULL REFERENCES catalog_expression(expression_id),
  release_id TEXT,
  ordering_key TEXT NOT NULL,
  doc JSONB NOT NULL,
  FOREIGN KEY (expression_id, release_id) REFERENCES catalog_release(expression_id, release_id)
);
CREATE INDEX IF NOT EXISTS catalog_review_page ON catalog_review(expression_id, ordering_key);
