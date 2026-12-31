CREATE TABLE IF NOT EXISTS favorite (
  member_google_id TEXT NOT NULL,
  expression_id TEXT NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (member_google_id, expression_id)
);
CREATE TABLE IF NOT EXISTS wishlist (
  member_google_id TEXT NOT NULL,
  expression_id TEXT NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (member_google_id, expression_id)
);
CREATE INDEX IF NOT EXISTS favorite_member_created ON favorite(member_google_id, created_at);
CREATE INDEX IF NOT EXISTS wishlist_member_created ON wishlist(member_google_id, created_at);
