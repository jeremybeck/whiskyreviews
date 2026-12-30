CREATE TABLE rating_claim (
    run_id TEXT NOT NULL REFERENCES extraction_run(run_id),
    archive_id TEXT NOT NULL REFERENCES archive_record(archive_id),
    review_id TEXT,
    raw_score TEXT,
    scale_min TEXT,
    scale_max TEXT,
    normalized_score REAL CHECK (normalized_score BETWEEN 0 AND 100),
    scale_source TEXT,
    match_method TEXT,
    status TEXT NOT NULL CHECK (status IN ('accepted', 'pending', 'excluded')),
    reason TEXT,
    PRIMARY KEY (run_id, archive_id),
    FOREIGN KEY (run_id, review_id) REFERENCES tasting_review(run_id, review_id),
    CHECK (status <> 'accepted' OR (review_id IS NOT NULL AND normalized_score IS NOT NULL
        AND scale_max IS NOT NULL AND scale_source IS NOT NULL))
);
CREATE UNIQUE INDEX accepted_rating_per_review ON rating_claim(review_id) WHERE status = 'accepted';
CREATE INDEX rating_claim_review ON rating_claim(review_id);
