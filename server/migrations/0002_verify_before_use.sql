-- Verification before use: each app copy has its own token, and a token works only once the link mailed for it was
-- pressed. accounts.token_hash stays (NOT NULL UNIQUE in 0001) but nothing reads it as a credential any more.

CREATE TABLE app_tokens (
  token_hash TEXT PRIMARY KEY,         -- SHA-256 of the token one app copy keeps
  account_id INTEGER NOT NULL,
  created_at INTEGER NOT NULL,
  verified_at INTEGER,                 -- when the link mailed for this token was pressed
  queued_at INTEGER,                   -- its mail waits for the daily run (the day's cap was reached)
  choices TEXT,                        -- the sign-up's choices (JSON), dropped once verified
  apply INTEGER NOT NULL DEFAULT 0     -- 1: it joined an account that was there; its choices are recorded when verified
);
CREATE INDEX app_tokens_account ON app_tokens (account_id);
CREATE INDEX app_tokens_queued ON app_tokens (queued_at) WHERE queued_at IS NOT NULL;

INSERT INTO app_tokens (token_hash, account_id, created_at, verified_at)
  SELECT token_hash, id, created_at, verified_at FROM accounts;

ALTER TABLE verify_tokens ADD COLUMN app_token_hash TEXT;
UPDATE verify_tokens SET app_token_hash = (SELECT token_hash FROM accounts WHERE accounts.id = verify_tokens.account_id);
CREATE INDEX verify_app_token ON verify_tokens (app_token_hash);

-- Resend and change-email requests, for their limits; kept a day.
CREATE TABLE mail_requests (
  token_hash TEXT NOT NULL,
  account_id INTEGER NOT NULL,
  created_at INTEGER NOT NULL
);
CREATE INDEX mail_requests_who ON mail_requests (account_id, created_at);
CREATE INDEX mail_requests_token ON mail_requests (token_hash, created_at);

-- Verification mails sent per UTC day, for the daily cap.
CREATE TABLE mail_days (
  day TEXT PRIMARY KEY,
  sent INTEGER NOT NULL
);
