CREATE TABLE IF NOT EXISTS member_pick (
  member_google_id TEXT NOT NULL,
  expression_id TEXT NOT NULL,
  position INTEGER NOT NULL CHECK (position BETWEEN 1 AND 3),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (member_google_id, expression_id),
  UNIQUE (member_google_id, position)
);
ALTER TABLE app_user ADD COLUMN IF NOT EXISTS onboarded_at TIMESTAMPTZ NULL;
