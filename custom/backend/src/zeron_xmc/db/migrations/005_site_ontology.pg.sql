-- ZERON 薪莫愁 extension schema v005 (PostgreSQL).
-- Site Ontology Operational Entity Graph: bi-temporal construction entities,
-- typed semantic links, provenance metadata, and SHACL / kinetic audit logs.

CREATE TABLE IF NOT EXISTS ext_zeron_xmc_ontology_entities (
  entity_uid    TEXT PRIMARY KEY,
  user_id       INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  project_id    TEXT NOT NULL,
  ontology_cls  TEXT NOT NULL,
  canonical_key TEXT NOT NULL,
  display_name  TEXT NOT NULL,
  payload_json  TEXT NOT NULL DEFAULT '{}',
  source_uri    TEXT NOT NULL DEFAULT '',
  fetch_status  TEXT NOT NULL DEFAULT 'success',
  confidence    DOUBLE PRECISION NOT NULL DEFAULT 1.0,
  valid_from    TEXT NOT NULL DEFAULT '',
  valid_to      TEXT NOT NULL DEFAULT '',
  observed_at   BIGINT NOT NULL,
  updated_at    BIGINT NOT NULL,
  UNIQUE (user_id, project_id, ontology_cls, canonical_key)
);

CREATE INDEX IF NOT EXISTS idx_ext_xmc_onto_ent_proj_cls
  ON ext_zeron_xmc_ontology_entities(user_id, project_id, ontology_cls);

CREATE TABLE IF NOT EXISTS ext_zeron_xmc_ontology_links (
  link_uid      TEXT PRIMARY KEY,
  user_id       INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  project_id    TEXT NOT NULL,
  predicate     TEXT NOT NULL,
  source_uid    TEXT NOT NULL REFERENCES ext_zeron_xmc_ontology_entities(entity_uid) ON DELETE CASCADE,
  target_uid    TEXT NOT NULL REFERENCES ext_zeron_xmc_ontology_entities(entity_uid) ON DELETE CASCADE,
  meta_json     TEXT NOT NULL DEFAULT '{}',
  observed_at   BIGINT NOT NULL,
  UNIQUE (user_id, project_id, predicate, source_uid, target_uid)
);

CREATE INDEX IF NOT EXISTS idx_ext_xmc_onto_links_src
  ON ext_zeron_xmc_ontology_links(user_id, project_id, source_uid);

CREATE TABLE IF NOT EXISTS ext_zeron_xmc_ontology_audits (
  audit_id        TEXT PRIMARY KEY,
  user_id         INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  project_id      TEXT NOT NULL,
  audit_kind      TEXT NOT NULL,
  conforms        INTEGER NOT NULL DEFAULT 1,
  violation_count INTEGER NOT NULL DEFAULT 0,
  warning_count   INTEGER NOT NULL DEFAULT 0,
  report_json     TEXT NOT NULL DEFAULT '{}',
  created_at      BIGINT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_ext_xmc_onto_audits_proj
  ON ext_zeron_xmc_ontology_audits(user_id, project_id, created_at DESC);
