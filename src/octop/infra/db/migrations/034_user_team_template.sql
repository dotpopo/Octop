-- Schema v34: saved team drafts.
--
-- A user's own team shape, captured from a composed or hand-edited draft. It
-- is a starting point, not a running team: confirming it summons the roster
-- into a conversation exactly like a built-in template does.

CREATE TABLE IF NOT EXISTS user_team_template (
  template_id TEXT PRIMARY KEY,
  user_id     INTEGER NOT NULL,
  name        TEXT NOT NULL,
  reason      TEXT NOT NULL DEFAULT '',
  roles_json  TEXT NOT NULL,
  created_at  INTEGER NOT NULL,
  updated_at  INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_user_team_template_user
  ON user_team_template(user_id, updated_at);

UPDATE _schema_version SET version = 34;
