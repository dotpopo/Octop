-- Schema v27: goal runtime columns + usage attribution (PostgreSQL).
-- IF NOT EXISTS keeps this replay-safe, matching the SQLite ensure helpers.

ALTER TABLE threads ADD COLUMN IF NOT EXISTS goal_gate TEXT;
ALTER TABLE threads ADD COLUMN IF NOT EXISTS goal_runtime TEXT;

ALTER TABLE usage_log ADD COLUMN IF NOT EXISTS job_id TEXT NOT NULL DEFAULT '';
ALTER TABLE usage_log ADD COLUMN IF NOT EXISTS goal_round INTEGER NOT NULL DEFAULT 0;
ALTER TABLE usage_log ADD COLUMN IF NOT EXISTS goal_revision INTEGER NOT NULL DEFAULT 0;
CREATE INDEX IF NOT EXISTS idx_usage_log_job ON usage_log(job_id, ts);

UPDATE _schema_version SET version = 27;
