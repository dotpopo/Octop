-- Schema v32 (PostgreSQL): rounds of a group answer.

CREATE TABLE IF NOT EXISTS room_round (
  id                 SERIAL PRIMARY KEY,
  round_id           TEXT   NOT NULL UNIQUE,
  thread_id          TEXT   NOT NULL,
  mode               TEXT   NOT NULL,
  trigger_message_id TEXT   NOT NULL,
  speakers_json      TEXT   NOT NULL,
  presentation       TEXT    NOT NULL DEFAULT 'verdict',
  summary_message_id TEXT,
  status             TEXT   NOT NULL DEFAULT 'open',
  opened_at          BIGINT NOT NULL,
  closed_at          BIGINT
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_room_round_open
  ON room_round(thread_id) WHERE status = 'open';

CREATE INDEX IF NOT EXISTS idx_room_round_thread
  ON room_round(thread_id, opened_at);

UPDATE _schema_version SET version = 32;
