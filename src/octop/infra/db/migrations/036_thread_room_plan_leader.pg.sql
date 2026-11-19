-- Schema v36 (PostgreSQL): the room's chair.

ALTER TABLE thread_room_plan ADD COLUMN IF NOT EXISTS leader_agent_id TEXT NOT NULL DEFAULT '';

UPDATE _schema_version SET version = 36;
