-- Bug reports from Field Agents' "Report a Bug". A report waits here until the maintainer's inbox has fetched it
-- (then it is deleted) or REPORT_KEEP_DAYS pass. No IP, no account: only what the person chose to send.
CREATE TABLE reports (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  created_at INTEGER NOT NULL,
  head TEXT NOT NULL,          -- JSON: text, email, version, windows, scale, log, actions, images [{name, masked, bytes}]
  bytes INTEGER NOT NULL       -- the whole report's size, for the storage cap
);
CREATE TABLE report_images (
  report_id INTEGER NOT NULL,
  idx INTEGER NOT NULL,
  png BLOB NOT NULL,
  PRIMARY KEY (report_id, idx)
);
CREATE TABLE report_days (
  day TEXT PRIMARY KEY,        -- UTC day
  n INTEGER NOT NULL           -- reports taken that day, all users
);
CREATE INDEX reports_created ON reports (created_at);
