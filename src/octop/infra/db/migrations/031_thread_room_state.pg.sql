-- Schema v31 (PostgreSQL): room mode per conversation.

CREATE TABLE IF NOT EXISTS thread_room_state (
  thread_id   TEXT PRIMARY KEY,
  mode        TEXT   NOT NULL DEFAULT 'dispatch',
  team_ack_at BIGINT,
  updated_at  BIGINT NOT NULL
);

UPDATE _schema_version SET version = 31;
