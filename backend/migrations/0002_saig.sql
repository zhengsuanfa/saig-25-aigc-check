-- SAIG large-model gateway: every paid call is recorded; second opinions and assist threads are stored
-- apart from local detections and reviews, so they never overwrite the local OCR conclusion.

CREATE TABLE workspace_settings (
  workspace_id TEXT PRIMARY KEY REFERENCES workspaces(id) ON DELETE CASCADE,
  second_opinion_enabled INTEGER NOT NULL DEFAULT 0,
  updated_at TEXT NOT NULL
);

CREATE TABLE llm_calls (
  id TEXT PRIMARY KEY,
  workspace_id TEXT REFERENCES workspaces(id) ON DELETE CASCADE,
  purpose TEXT NOT NULL,
  model TEXT,
  status TEXT NOT NULL CHECK (status IN ('ok','error')),
  error_code TEXT,
  http_status INTEGER,
  attempts INTEGER NOT NULL DEFAULT 0,
  repairs INTEGER NOT NULL DEFAULT 0,
  latency_ms INTEGER,
  upstream_request_id TEXT,
  request_id TEXT,
  created_at TEXT NOT NULL
);
CREATE INDEX idx_llm_calls_ws ON llm_calls(workspace_id, created_at);

CREATE TABLE second_opinions (
  id TEXT PRIMARY KEY,
  workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
  work_id TEXT NOT NULL REFERENCES works(id) ON DELETE CASCADE,
  batch_id TEXT REFERENCES batches(id) ON DELETE CASCADE,
  detection_id TEXT,
  status TEXT NOT NULL CHECK (status IN ('queued','running','ok','failed')),
  model TEXT,
  image_sha256 TEXT NOT NULL,
  sent_bytes INTEGER,
  sent_sha256 TEXT,
  result_json TEXT,
  error_code TEXT,
  error_message TEXT,
  llm_call_id TEXT,
  consent_json TEXT NOT NULL,
  created_at TEXT NOT NULL,
  finished_at TEXT
);
CREATE INDEX idx_second_opinions_work ON second_opinions(work_id, created_at);
CREATE INDEX idx_second_opinions_batch ON second_opinions(batch_id);

CREATE TABLE assist_threads (
  id TEXT PRIMARY KEY,
  workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
  work_id TEXT NOT NULL REFERENCES works(id) ON DELETE CASCADE,
  kind TEXT NOT NULL CHECK (kind IN ('review_note','source_summary')),
  model TEXT,
  messages_json TEXT NOT NULL,
  results_json TEXT NOT NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX idx_assist_threads_work ON assist_threads(work_id, kind);
