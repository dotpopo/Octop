-- Schema v26: session-scoped goals for /goal (durable, zero or one per thread).

ALTER TABLE threads ADD COLUMN goal_objective TEXT;
ALTER TABLE threads ADD COLUMN goal_phase TEXT;
ALTER TABLE threads ADD COLUMN goal_rounds INTEGER NOT NULL DEFAULT 0;
ALTER TABLE threads ADD COLUMN goal_max_rounds INTEGER NOT NULL DEFAULT 20;
ALTER TABLE threads ADD COLUMN goal_revision INTEGER NOT NULL DEFAULT 0;
ALTER TABLE threads ADD COLUMN goal_updated_at INTEGER;
ALTER TABLE threads ADD COLUMN goal_remaining TEXT;
ALTER TABLE threads ADD COLUMN goal_last_reason TEXT;

UPDATE _schema_version SET version = 26;
