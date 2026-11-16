-- Schema v29 (PostgreSQL): per-conversation expert roster.

CREATE TABLE IF NOT EXISTS thread_members (
  id             SERIAL PRIMARY KEY,
  member_id      TEXT    NOT NULL UNIQUE,
  thread_id      TEXT    NOT NULL,
  agent_id       TEXT    NOT NULL,
  role           TEXT    NOT NULL DEFAULT 'member',
  status         TEXT    NOT NULL DEFAULT 'active',
  source         TEXT    NOT NULL DEFAULT 'user',
  pinned_at      BIGINT,
  last_seen_seq  BIGINT  NOT NULL DEFAULT 0,
  added_by       INTEGER,
  created_at     BIGINT  NOT NULL,
  updated_at     BIGINT  NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_thread_members_unique
  ON thread_members(thread_id, agent_id);

CREATE INDEX IF NOT EXISTS idx_thread_members_thread
  ON thread_members(thread_id, status);

CREATE INDEX IF NOT EXISTS idx_thread_members_pin
  ON thread_members(thread_id, pinned_at);

UPDATE _schema_version SET version = 29;
