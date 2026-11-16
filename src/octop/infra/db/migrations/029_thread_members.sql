-- Schema v29: per-conversation expert roster.
-- One row per (thread, agent). Removing an expert flips status to 'removed';
-- summoning again revives the same row, so the unique key stays the identity.

CREATE TABLE IF NOT EXISTS thread_members (
  id             INTEGER PRIMARY KEY AUTOINCREMENT,
  member_id      TEXT    NOT NULL UNIQUE,
  thread_id      TEXT    NOT NULL,
  agent_id       TEXT    NOT NULL,
  role           TEXT    NOT NULL DEFAULT 'member',
  status         TEXT    NOT NULL DEFAULT 'active',
  source         TEXT    NOT NULL DEFAULT 'user',
  pinned_at      INTEGER,
  last_seen_seq  INTEGER NOT NULL DEFAULT 0,
  added_by       INTEGER,
  created_at     INTEGER NOT NULL,
  updated_at     INTEGER NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_thread_members_unique
  ON thread_members(thread_id, agent_id);

CREATE INDEX IF NOT EXISTS idx_thread_members_thread
  ON thread_members(thread_id, status);

CREATE INDEX IF NOT EXISTS idx_thread_members_pin
  ON thread_members(thread_id, pinned_at);

UPDATE _schema_version SET version = 29;
