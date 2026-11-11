-- Schema v26: session-scoped goals for /goal (PostgreSQL).
-- IF NOT EXISTS keeps this replay-safe, matching the SQLite ensure helpers.

ALTER TABLE threads ADD COLUMN IF NOT EXISTS goal_objective TEXT;
ALTER TABLE threads ADD COLUMN IF NOT EXISTS goal_phase TEXT;
ALTER TABLE threads ADD COLUMN IF NOT EXISTS goal_rounds INTEGER NOT NULL DEFAULT 0;
ALTER TABLE threads ADD COLUMN IF NOT EXISTS goal_max_rounds INTEGER NOT NULL DEFAULT 20;
ALTER TABLE threads ADD COLUMN IF NOT EXISTS goal_revision INTEGER NOT NULL DEFAULT 0;
ALTER TABLE threads ADD COLUMN IF NOT EXISTS goal_updated_at BIGINT;
ALTER TABLE threads ADD COLUMN IF NOT EXISTS goal_remaining TEXT;
ALTER TABLE threads ADD COLUMN IF NOT EXISTS goal_last_reason TEXT;

UPDATE _schema_version SET version = 26;
