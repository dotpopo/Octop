-- Schema v34 (PostgreSQL): saved team drafts.

CREATE TABLE IF NOT EXISTS user_team_template (
  template_id TEXT PRIMARY KEY,
  user_id     INTEGER NOT NULL,
  name        TEXT NOT NULL,
  reason      TEXT NOT NULL DEFAULT '',
  roles_json  TEXT NOT NULL,
  created_at  BIGINT NOT NULL,
  updated_at  BIGINT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_user_team_template_user
  ON user_team_template(user_id, updated_at);

UPDATE _schema_version SET version = 34;
