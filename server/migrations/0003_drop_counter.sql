-- The usage counter is gone: its tables, its consent records, what a waiting sign-up still holds for it, and the
-- add-on version nothing reads any more.
DROP TABLE pings;
DROP TABLE installs;
DELETE FROM consents WHERE purpose = 'counter';
UPDATE app_tokens SET choices = json_remove(choices, '$.install_id', '$.region', '$.counter') WHERE choices IS NOT NULL;
ALTER TABLE accounts DROP COLUMN app_version;
