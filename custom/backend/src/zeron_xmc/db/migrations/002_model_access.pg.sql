-- ZERON 薪莫愁 extension schema v002 (PostgreSQL).
-- Per-user model grant table + extension platform state KV table.

CREATE TABLE IF NOT EXISTS ext_zeron_xmc_user_model_grants (
  user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  model_ref   TEXT NOT NULL,
  granted_by  INTEGER REFERENCES users(id) ON DELETE SET NULL,
  created_at  INTEGER NOT NULL,
  PRIMARY KEY (user_id, model_ref)
);

CREATE INDEX IF NOT EXISTS idx_ext_zeron_xmc_user_model_grants_model_ref
  ON ext_zeron_xmc_user_model_grants(model_ref);

CREATE TABLE IF NOT EXISTS ext_zeron_xmc_platform_state (
  state_key   TEXT PRIMARY KEY,
  state_value TEXT NOT NULL,
  updated_at  INTEGER NOT NULL
);
