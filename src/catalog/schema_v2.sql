CREATE TABLE tasting_review (
    review_id TEXT PRIMARY KEY NOT NULL,
    run_id TEXT NOT NULL REFERENCES extraction_run(run_id),
    content_id TEXT NOT NULL REFERENCES source_content(content_id),
    reviewer TEXT NOT NULL,
    selected_unit_id TEXT NOT NULL REFERENCES extraction_unit(unit_id),
    matching_version TEXT NOT NULL,
    UNIQUE (run_id, selected_unit_id),
    UNIQUE (run_id, review_id)
);
CREATE INDEX tasting_review_content ON tasting_review(content_id);
CREATE TABLE unit_disposition (
    run_id TEXT NOT NULL REFERENCES extraction_run(run_id),
    unit_id TEXT NOT NULL REFERENCES extraction_unit(unit_id),
    review_id TEXT,
    disposition TEXT NOT NULL CHECK (disposition IN ('linked', 'pending', 'excluded')),
    reason TEXT NOT NULL,
    PRIMARY KEY (run_id, unit_id),
    FOREIGN KEY (run_id, review_id) REFERENCES tasting_review(run_id, review_id),
    CHECK ((disposition = 'linked') = (review_id IS NOT NULL))
);
CREATE INDEX unit_disposition_review ON unit_disposition(review_id);
