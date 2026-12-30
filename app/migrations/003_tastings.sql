CREATE TABLE IF NOT EXISTS tasting (
  id TEXT PRIMARY KEY,
  member_google_id TEXT NOT NULL,
  expression_id TEXT NOT NULL,
  release_id TEXT,
  rating NUMERIC(3,1) NOT NULL CHECK (rating >= 1 AND rating <= 10 AND mod(rating, 0.5) = 0),
  note TEXT NOT NULL CHECK (length(note) <= 20000),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (member_google_id, expression_id)
);
CREATE TABLE IF NOT EXISTS tasting_pick (
  tasting_id TEXT NOT NULL REFERENCES tasting(id) ON DELETE CASCADE,
  phase TEXT NOT NULL CHECK (phase IN ('nose','palate','finish')),
  concept_id TEXT NOT NULL,
  PRIMARY KEY (tasting_id, phase, concept_id)
);
CREATE INDEX IF NOT EXISTS tasting_member_created ON tasting(member_google_id, created_at);
CREATE INDEX IF NOT EXISTS tasting_expression ON tasting(expression_id);
