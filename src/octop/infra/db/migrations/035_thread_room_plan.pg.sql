-- Schema v35 (PostgreSQL): the room's working plan.

CREATE TABLE IF NOT EXISTS thread_room_plan (
  thread_id   TEXT PRIMARY KEY,
  template_id TEXT NOT NULL DEFAULT '',
  plan_text   TEXT NOT NULL DEFAULT '',
  created_at  BIGINT NOT NULL,
  updated_at  BIGINT NOT NULL
);

UPDATE _schema_version SET version = 35;
