-- Cloudflare D1 schema for etc46-exam-gateway inbox
CREATE TABLE IF NOT EXISTS inbox_events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  category TEXT NOT NULL,
  item_id TEXT NOT NULL,
  action TEXT NOT NULL,
  client_id TEXT NOT NULL,
  github_login TEXT NOT NULL DEFAULT '',
  payload_json TEXT NOT NULL,
  file_key TEXT NOT NULL DEFAULT '',
  pulled INTEGER NOT NULL DEFAULT 0,
  created_at INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_inbox_events_pulled_id ON inbox_events (pulled, id);
CREATE INDEX IF NOT EXISTS idx_inbox_events_category ON inbox_events (category, created_at);

CREATE TABLE IF NOT EXISTS inbox_files (
  file_key TEXT PRIMARY KEY,
  filename TEXT NOT NULL,
  content_base64 TEXT NOT NULL,
  size_bytes INTEGER NOT NULL,
  created_at INTEGER NOT NULL
);
