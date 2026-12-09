// claude-plus-api: sign-up, consent log and anonymous counter for claude-plus-fa.
// Cloudflare Worker + D1. No secrets here: RESEND_API_KEY and ATTEST_KEY are Worker secrets.
// Never log an e-mail, a token or an IP.

// ---- Retention and limits: change here ----
export const VERIFY_TTL_HOURS = 48;            // an e-mail verification link lives this long
export const RESEND_COOLDOWN_MINUTES = 60;     // a repeated sign-up of an unverified e-mail mails again only after this
export const MARKETING_RECORD_KEEP_YEARS = 5;  // after /delete, marketing consent records (no e-mail, no ids) are kept this long
export const UNVERIFIED_ACCOUNT_DAYS = 30;     // an account never verified is deleted after this
export const PING_IDLE_DAYS = 400;             // a counter row not seen for this long is deleted
export const ATTEST_DAYS = 90;                 // a sign-up attestation is good this long; the app renews it daily
export const MAX_BODY_BYTES = 2048;
export const DEFAULT_MAIL_FROM = "no-reply@mindcopy.me";

const DAY = 86400;
const enc = new TextEncoder();

// ---- helpers ----
const b64url = (bytes) => btoa(String.fromCharCode(...bytes)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
const newToken = () => b64url(crypto.getRandomValues(new Uint8Array(32)));
async function sha256(s) {
  const h = await crypto.subtle.digest("SHA-256", enc.encode(s));
  return [...new Uint8Array(h)].map((b) => b.toString(16).padStart(2, "0")).join("");
}
const HEADERS = { "cache-control": "no-store", "x-content-type-options": "nosniff", "referrer-policy": "no-referrer" };
const json = (status, obj) => new Response(JSON.stringify(obj), { status, headers: { ...HEADERS, "content-type": "application/json" } });
const fail = (status, error) => json(status, { error });
const day = (t) => new Date(t * 1000).toISOString().slice(0, 10);

// ---- validation: strict, unknown keys refused ----
const is = {
  email: (v) => typeof v === "string" && v.length <= 254 && /^[^\s@<>"',;:\\()]{1,64}@[a-z0-9-]+(\.[a-z0-9-]+)+$/i.test(v),
  uuid: (v) => typeof v === "string" && /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(v),
  version: (v) => typeof v === "string" && /^[A-Za-z0-9][A-Za-z0-9._+-]{0,31}$/.test(v),
  locale: (v) => typeof v === "string" && v.length <= 20 && /^[A-Za-z]{2,3}([-_][A-Za-z0-9]{2,8}){0,2}$/.test(v),
  os: (v) => typeof v === "string" && /^[A-Za-z0-9][A-Za-z0-9._ +-]{0,39}$/.test(v),
  region: (v) => v === "eu" || v === "other",
  token: (v) => typeof v === "string" && /^[A-Za-z0-9_-]{43}$/.test(v),
  bool: (v) => typeof v === "boolean",
  boolOrNull: (v) => v === null || typeof v === "boolean",
};

function check(body, spec) {
  if (!body || typeof body !== "object" || Array.isArray(body)) return null;
  for (const k of Object.keys(body)) if (!(k in spec)) return null;
  const out = {};
  for (const [k, [test, required]] of Object.entries(spec)) {
    if (!(k in body)) { if (required) return null; continue; }
    if (!test(body[k])) return null;
    out[k] = body[k];
  }
  return out;
}

async function readBody(request, spec) {
  if (!(request.headers.get("content-type") || "").toLowerCase().startsWith("application/json")) return { err: fail(415, "json_only") };
  const len = Number(request.headers.get("content-length") || 0);
  if (len > MAX_BODY_BYTES) return { err: fail(413, "too_large") };
  const text = await request.text();
  if (enc.encode(text).length > MAX_BODY_BYTES) return { err: fail(413, "too_large") };
  let parsed;
  try { parsed = JSON.parse(text); } catch { return { err: fail(400, "invalid") }; }
  const v = check(parsed, spec);
  return v ? { v } : { err: fail(400, "invalid") };
}

async function limited(env, request, kind) {
  const rl = kind === "ping" ? env.RL_PING : env.RL_STRICT;
  if (!rl) return false;
  const ip = request.headers.get("cf-connecting-ip") || "unknown";
  try { return !(await rl.limit({ key: kind + ":" + ip })).success; } catch { return false; }
}

// ---- e-mail (Resend over HTTPS); without RESEND_API_KEY nothing is sent ----
async function sendVerification(env, to, link) {
  if (!env.RESEND_API_KEY) return "disabled";
  const text =
    `Confirm your e-mail for claude-plus-fa:\n${link}\n\nThe link works for ${VERIFY_TTL_HOURS} hours. If you did not sign up, ignore this message.\n\n` +
    `claude-plus-fa için e-postanızı doğrulayın:\n${link}\n\nBağlantı ${VERIFY_TTL_HOURS} saat geçerlidir. Kaydı siz yapmadıysanız bu iletiyi yok sayın.\n`;
  try {
    const r = await fetch("https://api.resend.com/emails", {
      method: "POST",
      headers: { authorization: "Bearer " + env.RESEND_API_KEY, "content-type": "application/json" },
      body: JSON.stringify({ from: env.MAIL_FROM || DEFAULT_MAIL_FROM, to: [to], subject: "Confirm your e-mail / E-postanızı doğrulayın", text }),
    });
    return r.ok ? "sent" : "failed";
  } catch { return "failed"; }
}

// ---- the sign-up attestation: "<payload>.<Ed25519 signature>", both base64url ----
// payload {v, sub: SHA-256 of the account token (the account, as the app can check it), iat, exp}. The app holds only
// the public key (agent-panel-signup.py PUBLIC_KEY). ATTEST_KEY: the private key, PKCS#8 in base64. Null without it.
async function attestation(env, tokenHash, t) {
  if (!env.ATTEST_KEY) return null;
  const der = Uint8Array.from(atob(env.ATTEST_KEY), (c) => c.charCodeAt(0));
  const key = await crypto.subtle.importKey("pkcs8", der, { name: "Ed25519" }, false, ["sign"]);
  const body = b64url(enc.encode(JSON.stringify({ v: 1, sub: tokenHash, iat: t, exp: t + ATTEST_DAYS * DAY })));
  return body + "." + b64url(new Uint8Array(await crypto.subtle.sign("Ed25519", key, enc.encode(body))));
}

// ---- handlers ----
async function signup(env, request, t) {
  const { v, err } = await readBody(request, {
    email: [is.email, true], install_id: [is.uuid, true], terms_version: [is.version, true], notice_version: [is.version, true],
    marketing_consent: [is.bool, true], counter_consent: [is.boolOrNull, true], counter_region: [is.region, true],
    app_version: [is.version, true], locale: [is.locale, true],
  });
  if (err) return err;
  const email = v.email.toLowerCase();
  const token = newToken(), tokenHash = await sha256(token);
  const verify = newToken(), verifyHash = await sha256(verify);
  const rec = (purpose, value, version) =>
    env.DB.prepare("INSERT INTO consents (account_id, purpose, value, text_version, source, created_at) SELECT id, ?, ?, ?, 'app', ? FROM accounts WHERE token_hash = ?")
      .bind(purpose, value ? 1 : 0, version, t, tokenHash);
  const stmts = [
    env.DB.prepare("INSERT OR IGNORE INTO accounts (email, token_hash, created_at, locale, app_version) VALUES (?, ?, ?, ?, ?)")
      .bind(email, tokenHash, t, v.locale, v.app_version),
    env.DB.prepare("INSERT OR IGNORE INTO installs (install_id, account_id, counter_region, counter_consent, created_at) SELECT ?, id, ?, ?, ? FROM accounts WHERE token_hash = ?")
      .bind(v.install_id.toLowerCase(), v.counter_region, v.counter_consent === null ? null : v.counter_consent ? 1 : 0, t, tokenHash),
    rec("terms", true, v.terms_version),
    rec("notice", true, v.notice_version),
    rec("marketing", v.marketing_consent, v.notice_version),
  ];
  if (v.counter_consent !== null) stmts.push(rec("counter", v.counter_consent, v.notice_version));
  // a verification mail for a new account, or again for an unverified one after the cooldown
  stmts.push(
    env.DB.prepare(
      "INSERT INTO verify_tokens (token_hash, account_id, created_at, expires_at) SELECT ?, id, ?, ? FROM accounts WHERE email = ? AND verified_at IS NULL " +
      "AND NOT EXISTS (SELECT 1 FROM verify_tokens x WHERE x.account_id = accounts.id AND x.created_at > ?)")
      .bind(verifyHash, t, t + VERIFY_TTL_HOURS * 3600, email, t - RESEND_COOLDOWN_MINUTES * 60));
  const res = await env.DB.batch(stmts);
  const mailDue = res[res.length - 1].meta.changes === 1;
  let mail = env.RESEND_API_KEY ? "sent" : "disabled"; // the same answer whether or not the address was known
  if (mailDue) mail = await sendVerification(env, email, new URL("/verify?t=" + verify, request.url).href);
  // An address already registered gets a token that matches nothing: the response never says whether it exists.
  // Its attestation is made the same way, for that token: it opens the app, and /attest will not renew it.
  return json(200, { account_token: token, mail, attestation: await attestation(env, tokenHash, t) });
}

const PAGE = (en, tr) =>
  `<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>claude-plus-fa</title>` +
  `<body style="font:16px system-ui,sans-serif;max-width:32rem;margin:15vh auto;padding:0 1rem;color:#222"><h1 lang="en" style="font-size:1.3rem">${en}</h1><p lang="tr" style="color:#555">${tr}</p></body></html>`;
const page = (status, en, tr) => new Response(PAGE(en, tr), { status, headers: { ...HEADERS, "content-type": "text/html; charset=utf-8" } });

async function verify(env, request, t) {
  const tok = new URL(request.url).searchParams.get("t") || "";
  if (!is.token(tok)) return page(400, "This link is not valid.", "Bu bağlantı geçerli değil.");
  const h = await sha256(tok);
  const used = await env.DB.prepare("UPDATE verify_tokens SET used_at = ? WHERE token_hash = ? AND used_at IS NULL AND expires_at > ?").bind(t, h, t).run();
  if (used.meta.changes !== 1) return page(400, "This link has expired or was already used.", "Bu bağlantının süresi dolmuş ya da daha önce kullanılmış.");
  await env.DB.prepare("UPDATE accounts SET verified_at = ? WHERE verified_at IS NULL AND id = (SELECT account_id FROM verify_tokens WHERE token_hash = ?)").bind(t, h).run();
  return page(200, "Your e-mail is verified.", "E-postanız doğrulandı.");
}

async function ping(env, request, t) {
  const { v, err } = await readBody(request, { install_id: [is.uuid, true], app_version: [is.version, true], os: [is.os, true], region: [is.region, true] });
  if (err) return err;
  const id = v.install_id.toLowerCase();
  const inst = await env.DB.prepare("SELECT counter_region, counter_consent FROM installs WHERE install_id = ?").bind(id).first();
  const eu = v.region === "eu" || inst?.counter_region === "eu";
  const consent = inst ? inst.counter_consent : null;
  // EU: only with a granted consent. Elsewhere: unless this install declined or withdrew.
  if (!(consent === 1 || (!eu && consent !== 0))) return fail(403, "counter_not_allowed");
  const d = day(t);
  await env.DB.prepare(
    "INSERT INTO pings (install_id, first_seen, last_seen, app_version, os, region) VALUES (?, ?, ?, ?, ?, ?) " +
    "ON CONFLICT(install_id) DO UPDATE SET last_seen = excluded.last_seen, app_version = excluded.app_version, os = excluded.os, region = excluded.region")
    .bind(id, d, d, v.app_version, v.os, v.region).run();
  return json(200, { ok: true });
}

async function accountOf(env, token) {
  return env.DB.prepare("SELECT id FROM accounts WHERE token_hash = ?").bind(await sha256(token)).first();
}

async function consent(env, request, t) {
  const { v, err } = await readBody(request, { account_token: [is.token, true], marketing_consent: [is.bool, false], counter_consent: [is.bool, false] });
  if (err) return err;
  if (!("marketing_consent" in v) && !("counter_consent" in v)) return fail(400, "invalid");
  const acc = await accountOf(env, v.account_token);
  if (!acc) return fail(401, "unknown_token");
  const latest = (p) => env.DB.prepare("SELECT value, text_version FROM consents WHERE account_id = ? AND purpose = ? ORDER BY id DESC LIMIT 1").bind(acc.id, p).first();
  const stmts = [];
  const now = {};
  for (const [key, purpose] of [["marketing_consent", "marketing"], ["counter_consent", "counter"]]) {
    const cur = await latest(purpose);
    now[purpose] = cur ? cur.value === 1 : null;
    if (!(key in v) || (cur && (cur.value === 1) === v[key])) continue;
    now[purpose] = v[key];
    stmts.push(env.DB.prepare("INSERT INTO consents (account_id, purpose, value, text_version, source, created_at) VALUES (?, ?, ?, ?, 'app', ?)")
      .bind(acc.id, purpose, v[key] ? 1 : 0, cur ? cur.text_version : "unknown", t));
    if (purpose === "counter") {
      stmts.push(env.DB.prepare("UPDATE installs SET counter_consent = ? WHERE account_id = ?").bind(v[key] ? 1 : 0, acc.id));
      if (!v[key]) stmts.push(env.DB.prepare("DELETE FROM pings WHERE install_id IN (SELECT install_id FROM installs WHERE account_id = ?)").bind(acc.id));
    }
  }
  if (stmts.length) await env.DB.batch(stmts);
  return json(200, { ok: true, marketing_consent: now.marketing, counter_consent: now.counter });
}

// A fresh attestation for an account that still exists.
async function attest(env, request, t) {
  const { v, err } = await readBody(request, { account_token: [is.token, true] });
  if (err) return err;
  if (!(await accountOf(env, v.account_token))) return fail(401, "unknown_token");
  const a = await attestation(env, await sha256(v.account_token), t);
  return a ? json(200, { attestation: a }) : fail(503, "no_key");
}

// Deletes the e-mail, the install ids and the pings. Marketing consent records stay without any id (see the constant).
function deleteAccountStatements(env, id, t) {
  const q = (sql, ...a) => env.DB.prepare(sql).bind(...a);
  return [
    q("DELETE FROM pings WHERE install_id IN (SELECT install_id FROM installs WHERE account_id = ?)", id),
    q("DELETE FROM installs WHERE account_id = ?", id),
    q("DELETE FROM verify_tokens WHERE account_id = ?", id),
    q("DELETE FROM consents WHERE account_id = ? AND purpose <> 'marketing'", id),
    q("UPDATE consents SET account_id = NULL, account_deleted_at = ? WHERE account_id = ?", t, id),
    q("DELETE FROM accounts WHERE id = ?", id),
  ];
}

async function remove(env, request, t) {
  const { v, err } = await readBody(request, { account_token: [is.token, true] });
  if (err) return err;
  const acc = await accountOf(env, v.account_token);
  if (!acc) return fail(401, "unknown_token");
  await env.DB.batch(deleteAccountStatements(env, acc.id, t));
  return json(200, { ok: true });
}

export async function purge(env, t) {
  const stale = await env.DB.prepare("SELECT id FROM accounts WHERE verified_at IS NULL AND created_at < ?").bind(t - UNVERIFIED_ACCOUNT_DAYS * DAY).all();
  for (const r of stale.results) await env.DB.batch(deleteAccountStatements(env, r.id, t));
  await env.DB.batch([
    env.DB.prepare("DELETE FROM verify_tokens WHERE expires_at < ? OR used_at IS NOT NULL").bind(t),
    env.DB.prepare("DELETE FROM pings WHERE last_seen < ?").bind(day(t - PING_IDLE_DAYS * DAY)),
    env.DB.prepare("DELETE FROM consents WHERE account_deleted_at IS NOT NULL AND account_deleted_at < ?").bind(t - Math.round(MARKETING_RECORD_KEEP_YEARS * 365 * DAY)),
  ]);
}

const ROUTES = {
  "POST /signup": [signup, "strict"],
  "GET /verify": [verify, "strict"],
  "POST /ping": [ping, "ping"],
  "POST /consent": [consent, "strict"],
  "POST /delete": [remove, "strict"],
  "POST /attest": [attest, "strict"],
};

export async function handle(request, env, nowMs = Date.now()) {
  const url = new URL(request.url);
  if (request.method === "GET" && url.pathname === "/health") return json(200, { ok: true });
  const route = ROUTES[request.method + " " + url.pathname];
  if (!route) return fail(url.pathname in { "/signup": 1, "/verify": 1, "/ping": 1, "/consent": 1, "/delete": 1, "/attest": 1 } ? 405 : 404, "not_found");
  // CORS stays closed: no Access-Control headers, and a browser request (it carries Origin) is refused.
  if (request.headers.get("origin")) return fail(403, "app_only");
  if (await limited(env, request, route[1])) return fail(429, "rate_limited");
  try { return await route[0](env, request, Math.floor(nowMs / 1000)); } catch { return fail(500, "server_error"); }
}

export default {
  fetch: (request, env) => handle(request, env),
  scheduled: (_event, env, ctx) => ctx.waitUntil(purge(env, Math.floor(Date.now() / 1000))),
};
