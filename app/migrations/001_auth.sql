CREATE TABLE IF NOT EXISTS allowlist (
  email TEXT PRIMARY KEY CHECK (email = lower(email) AND length(email) > 0),
  added_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS app_user (
  google_id TEXT PRIMARY KEY,
  email TEXT NOT NULL,
  display_name TEXT NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS app_setting (
  name TEXT PRIMARY KEY,
  value TEXT NOT NULL
);
