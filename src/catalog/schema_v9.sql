CREATE TABLE review_redirect (
    source_id TEXT PRIMARY KEY NOT NULL REFERENCES tasting_review(review_id),
    target_id TEXT NOT NULL REFERENCES tasting_review(review_id),
    evidence TEXT NOT NULL CHECK (trim(evidence) <> ''),
    CHECK (source_id <> target_id)
);
CREATE INDEX review_redirect_target ON review_redirect(target_id);

CREATE VIEW active_tasting AS
SELECT t.* FROM tasting_review t
WHERE NOT EXISTS (SELECT 1 FROM review_redirect r WHERE r.source_id = t.review_id);

CREATE VIEW tasting_unit_disposition AS
SELECT d.run_id, d.unit_id, coalesce(r.target_id, d.review_id) AS review_id,
       d.disposition, d.reason, d.review_id AS original_review_id
FROM unit_disposition d LEFT JOIN review_redirect r ON r.source_id = d.review_id;

DROP VIEW provisional_tasting;
CREATE VIEW provisional_tasting AS
SELECT r.run_id, r.review_id, r.reviewer, u.unit_id, u.product_label, u.raw_claims, u.sections,
       c.content_id, c.locator, c.revision_hash, p.permalink
FROM active_tasting r
JOIN extraction_unit u ON u.unit_id = r.selected_unit_id
JOIN source_content c ON c.content_id = r.content_id
JOIN source_post p ON p.post_id = c.post_id
WHERE NOT EXISTS (SELECT 1 FROM review_assignment a WHERE a.review_id = r.review_id);
