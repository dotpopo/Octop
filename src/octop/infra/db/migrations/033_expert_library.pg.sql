-- Schema v33 (PostgreSQL): the browsable expert library.

CREATE TABLE IF NOT EXISTS expert_library (
  entry_id       TEXT PRIMARY KEY,
  department_key TEXT NOT NULL,
  department_zh  TEXT NOT NULL,
  department_en  TEXT NOT NULL DEFAULT '',
  slug           TEXT NOT NULL,
  label_zh       TEXT NOT NULL,
  label_en       TEXT NOT NULL DEFAULT '',
  summary_zh     TEXT NOT NULL DEFAULT '',
  summary_en     TEXT NOT NULL DEFAULT '',
  emoji          TEXT NOT NULL DEFAULT '',
  search_text    TEXT NOT NULL,
  body           TEXT NOT NULL DEFAULT '',
  updated_at     BIGINT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_expert_library_department
  ON expert_library(department_key);

UPDATE _schema_version SET version = 33;
