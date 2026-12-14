CREATE INDEX extraction_unit_label_nocase ON extraction_unit(product_label COLLATE NOCASE);

CREATE VIEW provisional_tasting AS
SELECT r.run_id, r.review_id, r.reviewer, u.unit_id, u.product_label, u.raw_claims, u.sections,
       c.content_id, c.locator, c.revision_hash, p.permalink
FROM tasting_review r
JOIN extraction_unit u ON u.unit_id = r.selected_unit_id
JOIN source_content c ON c.content_id = r.content_id
JOIN source_post p ON p.post_id = c.post_id
WHERE NOT EXISTS (SELECT 1 FROM review_assignment a WHERE a.review_id = r.review_id);
