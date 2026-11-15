-- Schema v28: immutable conversation share snapshots.
-- SQLite does NOT execute this file. Version 28 is applied by the idempotent
-- _ensure_conversation_shares_schema helper in migrate.py, exactly like v27.
-- This file is the canonical schema record; PostgreSQL runs the .pg.sql file.

CREATE TABLE IF NOT EXISTS conversation_shares (
  share_id               TEXT PRIMARY KEY,
  thread_id              TEXT NOT NULL REFERENCES threads(thread_id) ON DELETE CASCADE,
  agent_id               TEXT NOT NULL,
  created_by             INTEGER NOT NULL,
  created_at             INTEGER NOT NULL,
  anchor_message_id      TEXT NOT NULL,
  anchor_seq             INTEGER NOT NULL,
  selected_seqs_json     TEXT NOT NULL,
  title                  TEXT NOT NULL DEFAULT '',
  is_public              INTEGER NOT NULL DEFAULT 0,
  allowed_user_ids_json  TEXT NOT NULL DEFAULT '[]',
  revoked_at             INTEGER,
  document_json          TEXT NOT NULL,
  content_sha256         TEXT NOT NULL,
  message_count          INTEGER NOT NULL DEFAULT 0,
  process_event_count    INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_conversation_shares_thread
  ON conversation_shares(thread_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_conversation_shares_creator
  ON conversation_shares(created_by);

UPDATE _schema_version SET version = 28;
