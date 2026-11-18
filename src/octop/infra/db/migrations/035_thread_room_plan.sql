-- Schema v35: the room's working plan.
--
-- A summoned team knows who its members are, but not what order they work in
-- or what each one hands to the next. That knowledge lives with the template
-- the team came from, so it is stored with the room: one plan per
-- conversation, replaced when a new template is summoned.

CREATE TABLE IF NOT EXISTS thread_room_plan (
  thread_id   TEXT    PRIMARY KEY,
  template_id TEXT    NOT NULL DEFAULT '',
  plan_text   TEXT    NOT NULL DEFAULT '',
  created_at  INTEGER NOT NULL,
  updated_at  INTEGER NOT NULL
);

UPDATE _schema_version SET version = 35;
