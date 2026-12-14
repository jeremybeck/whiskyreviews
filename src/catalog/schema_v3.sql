CREATE TABLE producer (
    producer_id TEXT PRIMARY KEY NOT NULL,
    display_name TEXT NOT NULL
);
CREATE TABLE producer_alias (
    producer_id TEXT NOT NULL REFERENCES producer(producer_id),
    alias TEXT NOT NULL,
    alias_key TEXT NOT NULL,
    PRIMARY KEY (producer_id, alias_key)
);
CREATE INDEX producer_alias_lookup ON producer_alias(alias_key);
CREATE TABLE expression (
    expression_id TEXT PRIMARY KEY NOT NULL,
    display_name TEXT NOT NULL,
    age_status TEXT NOT NULL DEFAULT 'unknown' CHECK (age_status IN ('stated', 'nas', 'unknown')),
    age_years INTEGER CHECK (age_years >= 0),
    is_blend INTEGER CHECK (is_blend IN (0, 1)),
    CHECK ((age_status = 'stated') = (age_years IS NOT NULL))
);
CREATE TABLE expression_producer (
    expression_id TEXT NOT NULL REFERENCES expression(expression_id),
    producer_id TEXT NOT NULL REFERENCES producer(producer_id),
    role TEXT NOT NULL CHECK (role IN ('distiller', 'bottler', 'owner')),
    PRIMARY KEY (expression_id, producer_id, role)
);
CREATE TABLE expression_alias (
    expression_id TEXT NOT NULL REFERENCES expression(expression_id),
    scope_producer_id TEXT REFERENCES producer(producer_id),
    alias TEXT NOT NULL,
    alias_key TEXT NOT NULL
);
CREATE UNIQUE INDEX scoped_expression_alias ON expression_alias(
    expression_id, coalesce(scope_producer_id, ''), alias_key
);
CREATE INDEX expression_alias_lookup ON expression_alias(alias_key, scope_producer_id);
CREATE TABLE whiskey_release (
    release_id TEXT PRIMARY KEY NOT NULL,
    expression_id TEXT NOT NULL REFERENCES expression(expression_id),
    display_name TEXT,
    batch TEXT,
    vintage_year INTEGER CHECK (vintage_year > 0),
    bottling_year INTEGER CHECK (bottling_year > 0),
    cask TEXT,
    abv REAL CHECK (abv BETWEEN 0 AND 100),
    UNIQUE (expression_id, release_id)
);
CREATE TABLE catalog_attribute (
    expression_id TEXT NOT NULL REFERENCES expression(expression_id),
    attribute TEXT NOT NULL CHECK (attribute IN ('country', 'region', 'designation', 'style', 'grain', 'maturation')),
    value TEXT NOT NULL,
    evidence TEXT NOT NULL,
    PRIMARY KEY (expression_id, attribute, value)
);
CREATE TABLE review_assignment (
    review_id TEXT PRIMARY KEY NOT NULL REFERENCES tasting_review(review_id),
    expression_id TEXT NOT NULL REFERENCES expression(expression_id),
    release_id TEXT,
    evidence TEXT NOT NULL,
    FOREIGN KEY (expression_id, release_id) REFERENCES whiskey_release(expression_id, release_id)
);
CREATE INDEX review_assignment_expression ON review_assignment(expression_id, review_id);
CREATE TABLE legacy_whiskey_crosswalk (
    whiskey_id TEXT PRIMARY KEY NOT NULL,
    expression_id TEXT NOT NULL REFERENCES expression(expression_id),
    release_id TEXT,
    FOREIGN KEY (expression_id, release_id) REFERENCES whiskey_release(expression_id, release_id)
);
