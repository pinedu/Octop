-- ZERON 薪莫愁 extension schema (SQLite).
-- Never touches upstream _schema_version or upstream table definitions.

CREATE TABLE IF NOT EXISTS ext_zeron_xmc_branding_settings (
  id             INTEGER PRIMARY KEY CHECK (id = 1),
  product_name   TEXT,
  short_name     TEXT,
  primary_color  TEXT,
  updated_by     TEXT,
  updated_at     INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS ext_zeron_xmc_user_profiles (
  user_id      INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
  employee_no  TEXT NOT NULL DEFAULT '',
  department   TEXT NOT NULL DEFAULT '',
  job_title    TEXT NOT NULL DEFAULT '',
  cost_center  TEXT NOT NULL DEFAULT '',
  notes        TEXT NOT NULL DEFAULT '',
  updated_at   INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS ext_zeron_xmc_audit_events (
  id              INTEGER PRIMARY KEY AUTOINCREMENT,
  actor_user_id   INTEGER REFERENCES users(id) ON DELETE SET NULL,
  actor_username  TEXT NOT NULL DEFAULT '',
  event_type      TEXT NOT NULL,
  target          TEXT NOT NULL DEFAULT '',
  payload_json    TEXT NOT NULL DEFAULT '{}',
  created_at      INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_ext_zeron_xmc_audit_events_created_at
  ON ext_zeron_xmc_audit_events(created_at DESC);

CREATE INDEX IF NOT EXISTS idx_ext_zeron_xmc_audit_events_event_type
  ON ext_zeron_xmc_audit_events(event_type);
