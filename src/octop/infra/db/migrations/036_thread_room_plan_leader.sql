-- Schema v36: the room's chair.
--
-- The member who leads the room. Empty means nobody was chosen, and the
-- first member in the dispatch order takes it.

ALTER TABLE thread_room_plan ADD COLUMN leader_agent_id TEXT NOT NULL DEFAULT '';

UPDATE _schema_version SET version = 36;
