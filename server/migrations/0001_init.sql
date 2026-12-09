-- claude-plus-api: sign-up, consent log, anonymous counter.
CREATE TABLE accounts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  email TEXT NOT NULL UNIQUE,          -- lower-cased
  token_hash TEXT NOT NULL UNIQUE,     -- SHA-256 of the account token the app keeps
  created_at INTEGER NOT NULL,         -- epoch seconds
  verified_at INTEGER,
  locale TEXT,
  app_version TEXT
);

CREATE TABLE installs (
  install_id TEXT PRIMARY KEY,         -- random uuid made by the app
  account_id INTEGER NOT NULL,
  counter_region TEXT NOT NULL,        -- 'eu' | 'other'
  counter_consent INTEGER,             -- NULL not asked, 1 granted, 0 declined or withdrawn
  created_at INTEGER NOT NULL
);
CREATE INDEX installs_account ON installs (account_id);

-- One row per consent event, never updated. account_id becomes NULL when the account is deleted
-- (only marketing rows are kept then; see MARKETING_RECORD_KEEP_YEARS in src/worker.js).
CREATE TABLE consents (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  account_id INTEGER,
  purpose TEXT NOT NULL,               -- 'terms' | 'notice' | 'marketing' | 'counter'
  value INTEGER NOT NULL,              -- 1 granted / accepted / displayed, 0 refused or withdrawn
  text_version TEXT NOT NULL,
  source TEXT NOT NULL,                -- 'app'
  created_at INTEGER NOT NULL,
  account_deleted_at INTEGER
);
CREATE INDEX consents_account ON consents (account_id, purpose, id);

CREATE TABLE verify_tokens (
  token_hash TEXT PRIMARY KEY,
  account_id INTEGER NOT NULL,
  created_at INTEGER NOT NULL,
  expires_at INTEGER NOT NULL,
  used_at INTEGER
);
CREATE INDEX verify_account ON verify_tokens (account_id, created_at);

-- The anonymous counter. No IP, no e-mail, no account column. Days are UTC dates.
CREATE TABLE pings (
  install_id TEXT PRIMARY KEY,
  first_seen TEXT NOT NULL,
  last_seen TEXT NOT NULL,
  app_version TEXT NOT NULL,
  os TEXT NOT NULL,
  region TEXT NOT NULL
);
