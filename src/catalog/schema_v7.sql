CREATE TABLE expression_profile (
    run_id TEXT NOT NULL REFERENCES extraction_run(run_id),
    expression_id TEXT NOT NULL REFERENCES expression(expression_id),
    profile_json TEXT NOT NULL,
    PRIMARY KEY (run_id, expression_id)
);
