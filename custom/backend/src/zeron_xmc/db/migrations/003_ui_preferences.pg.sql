-- ZERON 薪莫愁 extension schema v003 (PostgreSQL).
-- Per-user cross-device UI preference roaming store (theme, pinned/hidden experts,
-- chat composer remembered knowledge/connectors, layout & view preferences).

CREATE TABLE IF NOT EXISTS ext_zeron_xmc_user_ui_preferences (
  user_id     INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
  prefs_json  TEXT NOT NULL DEFAULT '{}',
  updated_at  INTEGER NOT NULL
);
