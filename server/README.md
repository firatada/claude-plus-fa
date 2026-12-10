# claude-plus-api

The small server behind claude-plus-fa's sign-up and anonymous counter. A Cloudflare Worker with a D1 database, on Cloudflare's free plan. It is not part of the release zip and is never installed on a user's PC.

Live address: https://claude-plus-api.firatada-com.workers.dev (workers.dev, no custom domain yet).

## Endpoints

JSON in, JSON out, bodies up to 2 KB, `Content-Type: application/json` required. CORS is closed: no `Access-Control-*` header is sent and a request carrying an `Origin` header is refused, so only the app can call it. Per IP, Cloudflare's rate limit allows 5 calls a minute on `/signup`, `/verify`, `/resend`, `/change-email`, `/consent`, `/delete`, `/attest`, and 30 each on `/status` and `/ping`; over it the answer is 429. The limit is Cloudflare's own and approximate (counted per location, so a burst over many connections can pass a few extra calls).

| Call | Does |
|---|---|
| `GET /health` | `{ok:true}` |
| `GET /mascot.png` | The e-mail's picture (240 px PNG, cached a week). |
| `POST /signup` | Stores the account unverified with one consent record each for terms, notice, marketing and (when asked) the counter, mails the link; returns `{account_token, pending:true, mail}`, no attestation. `mail`: `sent`, `queued` (the daily cap), `failed` (Resend refused) or `disabled` (no key; everything is stored all the same). A known address gets the same answer and a token of its own: it works only once the link mailed for it is pressed, and until then nothing of that account changes. |
| `GET /verify?t=` | The e-mail's button: marks that token and its account verified and shows one short page, English or Turkish by `Accept-Language`. A link works once and for 24 hours; pressed again it shows the same page and changes nothing. |
| `POST /status` | `{account_token}`: `{verified:true, attestation}`, or `{verified:false, queued, expired}` (plus `mail:"disabled"` without the key); 401 once the account is gone. |
| `POST /resend` | `{account_token}`: a new link, the old one stops working; `{ok, mail}`. 429 `{error:"resend_limit", scope:"hour"\|"day", retry_after}`; 409 once verified. |
| `POST /change-email` | `{account_token, email}`: another address for an unverified sign-up and a new link to it, same limits; 409 once verified. An account already at that address is not touched: this token joins it, to be proved by the link. |
| `POST /ping` | `{install_id, app_version, os, region}`: counts an install as active. Accepted if the install has counter consent, or its region is not `eu` and it has not declined or withdrawn. |
| `POST /consent` | `{account_token, marketing_consent?, counter_consent?}`: a change, withdrawal included, becomes a new consent record. Withdrawing the counter deletes that install's counter row. 403 while unverified. |
| `POST /delete` | `{account_token}`: deletes the e-mail, the install ids and the counter rows. An unverified token on an account that is not only its own deletes just itself. |
| `POST /attest` | `{account_token}`: a fresh `{attestation}` for a verified account; 403 `unverified`, 401 once it is gone, 503 without the signing key. |

`signup` takes `{email, install_id, terms_version, notice_version, marketing_consent, counter_consent (bool or null), counter_region ("eu"|"other"), app_version, locale}`; unknown fields are refused.

## Attestation

What the app needs to count as signed up: `<payload>.<signature>`, both base64url, the signature Ed25519 over the payload text. Payload `{v: 1, sub: SHA-256 of the account token, iat, exp}`, `exp` `ATTEST_DAYS` after `iat`. Only a verified token gets one. Nothing is stored for it. The private key is the Worker secret `ATTEST_KEY` (PKCS#8, base64), never in the repo; the public key is `PUBLIC_KEY` in `agent-panel-signup.py`. A new key pair means a new `PUBLIC_KEY` in a new release, and older copies then refuse what the server signs.

New pair, in `server/` (stores the private key, prints the public one): `node -e "const c=require('crypto'),k=c.generateKeyPairSync('ed25519');require('child_process').execSync('npx wrangler@4 secret put ATTEST_KEY',{input:k.privateKey.export({type:'pkcs8',format:'der'}).toString('base64')});console.log(k.publicKey.export({format:'jwk'}).x)"`

## What it stores

- `accounts`: e-mail (lower-cased), created and verified times, locale, app version (`token_hash` is left from the first schema and opens nothing).
- `app_tokens`: SHA-256 of each app copy's token, its account, verified time, whether its mail is queued, and until it is verified the sign-up's choices.
- `installs`: install id, its account, counter region, counter consent state.
- `consents`: one row per event, never updated: purpose (`terms`, `notice`, `marketing`, `counter`), value, text version, source `app`, time.
- `verify_tokens`: SHA-256 of each link's token, the app token it verifies, expiry, used time.
- `mail_requests`: who asked for a new link and when, for the limits; kept a day.
- `mail_days`: how many mails went out each day, for the cap.
- `pings`: install id, first and last day seen, last app version, OS name, region. No IP, no e-mail, no account column; the only way to tie a counter row to an account is its install id in `installs`, which `/delete` and a counter withdrawal remove together.

Tokens are random and only their hashes are kept. The Worker logs nothing and keeps no IP; the IP goes only to Cloudflare's rate limiter and, as for every Worker, Cloudflare's own logs.

## Limits and retention (constants at the top of `src/worker.js`)

| Constant | Now | Meaning |
|---|---|---|
| `ATTEST_DAYS` | 90 | an attestation's life |
| `VERIFY_TTL_HOURS` | 24 | a verification link's life |
| `RESEND_PER_HOUR`, `RESEND_PER_DAY` | 3, 6 | new links an account may ask for (resend, change of e-mail, signing up again with its address) |
| `MAILS_PER_DAY` | 90 | mails a UTC day, all users (Resend's free plan allows about 100) |
| `QUEUE_KEEP_DAYS` | 3 | a mail held back by the cap waits this long, then is dropped |
| `UNVERIFIED_ACCOUNT_DAYS` | 7 | an account never verified is deleted with its data |
| `MARKETING_RECORD_KEEP_YEARS` | 5 | after `/delete`, marketing consent records stay this long, with no e-mail and no id, only the purpose, value, text version, time and delete time; the other records go at once |
| `PING_IDLE_DAYS` | 400 | a counter row not seen for this long is deleted |

## The daily run

A cron trigger (03:17 UTC) deletes accounts unverified for 7 days, app tokens never proved, expired links, old request and day counts, idle counter rows and expired marketing records; then it sends the queued mails, oldest first, as many as the day's cap allows, in one call to Resend's batch address. It uses a fixed number of queries however many rows there are. The cap counts per UTC day, so a queued mail goes out at the next 03:17.

## E-mail

Verification mail goes through Resend's HTTPS API from `Field Agents <MAIL_FROM>` (a var in `wrangler.toml`: `no-reply@firatada.com`; the domain must be verified in the Resend team the key belongs to), using the Worker secret `RESEND_API_KEY`. Without the secret the Worker still runs: `/signup` stores everything, answers `mail: "disabled"` and sends nothing. The mail is a service message only: HTML with the mascot and one button, and a plain-text part carrying the address, in Turkish when the sign-up's locale is Turkish, else English (`src/mail.js`). `src/mascot.js` is made from `mascot/logo.png` by `python tools/mail-mascot.py`.

Set the secret (never in the repo), in `server/`: `npx -y wrangler@4 secret put RESEND_API_KEY`, then paste the key at the prompt.

## Free plan

Everything here fits Cloudflare's free plans, with no payment method needed to stay on them: Workers Free allows 100,000 requests a day and 10 ms CPU per call; D1 Free allows 5 million rows read and 100,000 rows written a day and 5 GB in all (500 MB a database); cron triggers and the rate limit binding are included. Checked on 2026-12-09 against Cloudflare's documentation.

## Deploy

In `server/`, signed in to the right Cloudflare account (set `CLOUDFLARE_ACCOUNT_ID` when the login has several):

1. `npx wrangler@4 d1 create claude-plus-api`, then put its id into `database_id` in `wrangler.toml`.
2. `npx wrangler@4 d1 migrations apply claude-plus-api --remote`
3. `npx wrangler@4 deploy`
4. Check `/health`.

A schema change is a new file in `migrations/`, never an edit of an applied one.

## Tests

`python -I tools/test-server.py` (or `npm test` in `server/`): Node's test runner on an in-memory stand-in for D1; no real database, no network, no mail. Needs Node 22 or newer.
