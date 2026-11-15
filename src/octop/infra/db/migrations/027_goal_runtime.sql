-- Schema v27: goal runtime columns + usage attribution.
--
-- SQLite does NOT execute this file. Like v24/v25/v26, version 27 is applied by
-- the idempotent ``_ensure_goal_runtime_schema`` helper in migrate.py so a
-- partially upgraded database can replay it safely. This file is the canonical
-- schema record; PostgreSQL runs the matching .pg.sql file.

ALTER TABLE threads ADD COLUMN goal_gate TEXT;
ALTER TABLE threads ADD COLUMN goal_runtime TEXT;

ALTER TABLE usage_log ADD COLUMN job_id TEXT NOT NULL DEFAULT '';
ALTER TABLE usage_log ADD COLUMN goal_round INTEGER NOT NULL DEFAULT 0;
ALTER TABLE usage_log ADD COLUMN goal_revision INTEGER NOT NULL DEFAULT 0;
CREATE INDEX IF NOT EXISTS idx_usage_log_job ON usage_log(job_id, ts);

UPDATE _schema_version SET version = 27;
