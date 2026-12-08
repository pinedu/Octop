-- ZERON 薪莫愁 extension schema v006 (PostgreSQL).
-- OntoStudio human-in-the-loop certifications (trade aliases, schema mappings,
-- SHACL thresholds) and project lifecycle stage bindings for smart expert recommendations.

CREATE TABLE IF NOT EXISTS ext_zeron_xmc_ontology_certifications (
  cert_id       TEXT PRIMARY KEY,
  cert_kind     TEXT NOT NULL,
  target_key    TEXT NOT NULL,
  status        TEXT NOT NULL DEFAULT 'certified',
  payload_json  TEXT NOT NULL DEFAULT '{}',
  certified_by  TEXT NOT NULL DEFAULT '',
  notes         TEXT NOT NULL DEFAULT '',
  created_at    BIGINT NOT NULL,
  updated_at    BIGINT NOT NULL,
  UNIQUE (cert_kind, target_key)
);

CREATE INDEX IF NOT EXISTS idx_ext_xmc_onto_cert_kind_status
  ON ext_zeron_xmc_ontology_certifications(cert_kind, status, updated_at DESC);

CREATE TABLE IF NOT EXISTS ext_zeron_xmc_project_lifecycle (
  project_id      TEXT PRIMARY KEY,
  user_id         INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  lifecycle_stage TEXT NOT NULL DEFAULT 'structure',
  perspective     TEXT NOT NULL DEFAULT 'owner',
  updated_at      BIGINT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_ext_xmc_proj_lifecycle_user
  ON ext_zeron_xmc_project_lifecycle(user_id, updated_at DESC);
