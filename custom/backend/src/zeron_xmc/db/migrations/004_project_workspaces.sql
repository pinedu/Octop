-- ZERON 薪莫愁 extension schema v004 (SQLite).
-- Project Workspaces: user projects, per-device local folder bindings, and
-- thread-to-project ownership/execution mode mapping.

CREATE TABLE IF NOT EXISTS ext_zeron_xmc_projects (
  project_id       TEXT PRIMARY KEY,
  user_id          INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  name             TEXT NOT NULL,
  default_agent_id TEXT,
  allow_execute    INTEGER NOT NULL DEFAULT 1,
  sort_order       INTEGER NOT NULL DEFAULT 0,
  created_at       INTEGER NOT NULL,
  updated_at       INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_ext_xmc_projects_user
  ON ext_zeron_xmc_projects(user_id, updated_at DESC);

CREATE TABLE IF NOT EXISTS ext_zeron_xmc_project_bindings (
  project_id   TEXT NOT NULL REFERENCES ext_zeron_xmc_projects(project_id) ON DELETE CASCADE,
  device_id    TEXT NOT NULL,
  hostname     TEXT NOT NULL DEFAULT '',
  platform     TEXT NOT NULL DEFAULT '',
  local_path   TEXT NOT NULL,
  last_seen_at INTEGER NOT NULL,
  updated_at   INTEGER NOT NULL,
  PRIMARY KEY (project_id, device_id)
);

CREATE INDEX IF NOT EXISTS idx_ext_xmc_project_bindings_device
  ON ext_zeron_xmc_project_bindings(device_id);

CREATE TABLE IF NOT EXISTS ext_zeron_xmc_thread_projects (
  thread_id      TEXT PRIMARY KEY,
  project_id     TEXT NOT NULL REFERENCES ext_zeron_xmc_projects(project_id) ON DELETE CASCADE,
  user_id        INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  agent_id       TEXT NOT NULL,
  execution_mode TEXT NOT NULL DEFAULT 'local',
  assigned_at    INTEGER NOT NULL,
  updated_at     INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_ext_xmc_thread_projects_user_proj
  ON ext_zeron_xmc_thread_projects(user_id, project_id);
