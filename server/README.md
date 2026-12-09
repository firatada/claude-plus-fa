# claude-plus-api

The small server behind claude-plus-fa's sign-up and anonymous counter. A Cloudflare Worker with a D1 database, on Cloudflare's free plan. It is not part of the release zip and is never installed on a user's PC.

Live address: https://claude-plus-api.firatada-com.workers.dev (workers.dev, no custom domain yet).

## Endpoints

JSON in, JSON out, bodies up to 2 KB, `Content-Type: application/json` required. CORS is closed: no `Access-Control-*` header is sent and a request carrying an `Origin` header is refused, so only the app can call it. Per IP, Cloudflare's rate limit allows 5 calls a minute on `/signup`, `/verify`, `/consent`, `/delete`, `/attest` and 30 on `/ping`; over it the answer is 429. The limit is Cloudflare's own and approximate (counted per location, so a burst over many connections can pass a few extra calls).

| Call | Does |
|---|---|
| `GET /health` | `{ok:true}` |
| `POST /signup` | Stores the account and one consent record each for terms, notice, marketing and (when asked) the counter; returns `{account_token, mail, attestation}` and sends the verification e-mail. The same e-mail again gives the same kind of answer, changes no consent and leaks nothing: the token returned then opens nothing on the server (its attestation lets that app in, and cannot be renewed). An unverified address is mailed again after 60 minutes. |
| `GET /verify?t=` | Marks the e-mail verified; a short English and Turkish page. A link works once and for 48 hours. |
| `POST /ping` | `{install_id, app_version, os, region}`: counts an install as active. Accepted if the install has counter consent, or its region is not `eu` and it has not declined or withdrawn. |
| `POST /consent` | `{account_token, marketing_consent?, counter_consent?}`: a change, withdrawal included, becomes a new consent record. Withdrawing the counter deletes that install's counter row. |
| `POST /delete` | `{account_token}`: deletes the e-mail, the install ids and the counter rows. |
| `POST /attest` | `{account_token}`: a fresh `{attestation}` while the account exists; 401 once it does not, 503 without the signing key. |

`signup` takes `{email, install_id, terms_version, notice_version, marketing_consent, counter_consent (bool or null), counter_region ("eu"|"other"), app_version, locale}`; unknown fields are refused.

## Attestation

What the app needs to count as signed up: `<payload>.<signature>`, both base64url, the signature Ed25519 over the payload text. Payload `{v: 1, sub: SHA-256 of the account token, iat, exp}`, `exp` `ATTEST_DAYS` after `iat`. Nothing is stored for it. The private key is the Worker secret `ATTEST_KEY` (PKCS#8, base64), never in the repo; the public key is `PUBLIC_KEY` in `agent-panel-signup.py`. A new key pair means a new `PUBLIC_KEY` in a new release, and older copies then refuse what the server signs.

New pair, in `server/` (stores the private key, prints the public one): `node -e "const c=require('crypto'),k=c.generateKeyPairSync('ed25519');require('child_process').execSync('npx wrangler@4 secret put ATTEST_KEY',{input:k.privateKey.export({type:'pkcs8',format:'der'}).toString('base64')});console.log(k.publicKey.export({format:'jwk'}).x)"`

## What it stores

- `accounts`: e-mail (lower-cased), SHA-256 of the account token, created and verified times, locale, app version.
- `installs`: install id, its account, counter region, counter consent state.
- `consents`: one row per event, never updated: purpose (`terms`, `notice`, `marketing`, `counter`), value, text version, source `app`, time.
- `verify_tokens`: SHA-256 of each link's token, expiry, used time.
- `pings`: install id, first and last day seen, last app version, OS name, region. No IP, no e-mail, no account column; the only way to tie a counter row to an account is its install id in `installs`, which `/delete` and a counter withdrawal remove together.

Tokens are random and only their hashes are kept. The Worker logs nothing and keeps no IP; the IP goes only to Cloudflare's rate limiter and, as for every Worker, Cloudflare's own logs.

## Retention (constants at the top of `src/worker.js`)

| Constant | Now | Meaning |
|---|---|---|
| `ATTEST_DAYS` | 90 | an attestation's life |
| `VERIFY_TTL_HOURS` | 48 | a verification link's life |
| `RESEND_COOLDOWN_MINUTES` | 60 | wait before an unverified address is mailed again |
| `MARKETING_RECORD_KEEP_YEARS` | 5 | after `/delete`, marketing consent records stay this long, with no e-mail and no id, only the purpose, value, text version, time and delete time; the other records go at once |
| `UNVERIFIED_ACCOUNT_DAYS` | 30 | an account never verified is deleted |
| `PING_IDLE_DAYS` | 400 | a counter row not seen for this long is deleted |

A daily cron (03:17 UTC) applies the last three and removes used and expired tokens. An account deleted as unverified cannot renew its attestation, so while no mail is sent, its user meets the form again within 90 days.

## E-mail

Verification mail goes through Resend's HTTPS API from `MAIL_FROM` (a var in `wrangler.toml`: `no-reply@mindcopy.me`, a domain verified in Resend), using the Worker secret `RESEND_API_KEY`. Without the secret the Worker still runs: `/signup` stores everything, answers `mail: "disabled"` and sends nothing. The mail is English and Turkish and is a service message only.

Set the secret (never in the repo): `npx wrangler@4 secret put RESEND_API_KEY` in `server/`.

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
