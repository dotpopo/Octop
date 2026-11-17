-- Schema v31: room mode per conversation.
-- dispatch is the existing behaviour (the host picks one responder);
-- discussion lets the active roster speak in order.

CREATE TABLE IF NOT EXISTS thread_room_state (
  thread_id   TEXT PRIMARY KEY,
  mode        TEXT    NOT NULL DEFAULT 'dispatch',
  team_ack_at INTEGER,
  updated_at  INTEGER NOT NULL
);

UPDATE _schema_version SET version = 31;
