// claude-plus-api: sign-up, consent log and anonymous counter for claude-plus-fa.
// Cloudflare Worker + D1. No secrets here: RESEND_API_KEY and ATTEST_KEY are Worker secrets.
// Never log an e-mail, a token or an IP.

import { verificationMail, verifyPage, languageOf, languageAccepted } from "./mail.js";
import { MASCOT_B64 } from "./mascot.js";

// ---- Retention and limits: change here ----
export const VERIFY_TTL_HOURS = 24;            // an e-mail verification link lives this long
export const MAILS_PER_DAY = 90;               // verification mails a UTC day, all users (Resend's free plan: about 100)
export const QUEUE_KEEP_DAYS = 3;              // a mail held back by that cap waits this long for the daily run, then is dropped
export const RESEND_PER_HOUR = 3;              // new links one account may ask for (resend, change of e-mail) in an hour
export const RESEND_PER_DAY = 6;               // and in a day
export const MARKETING_RECORD_KEEP_YEARS = 5;  // after /delete, marketing consent records (no e-mail, no ids) are kept this long
export const UNVERIFIED_ACCOUNT_DAYS = 7;      // an account never verified is deleted after this
export const PING_IDLE_DAYS = 400;             // a counter row not seen for this long is deleted
export const ATTEST_DAYS = 90;                 // a sign-up attestation is good this long; the app renews it daily
export const MAX_BODY_BYTES = 2048;
export const DEFAULT_MAIL_FROM = "no-reply@firatada.com";
export const MAIL_NAME = "Field Agents";
export const PUBLIC_URL = "https://claude-plus-api.firatada-com.workers.dev"; // where the cron's mails point; var PUBLIC_URL overrides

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
  const rl = kind === "ping" ? env.RL_PING : kind === "status" ? env.RL_STATUS : env.RL_STRICT;
  if (!rl) return false;
  const ip = request.headers.get("cf-connecting-ip") || "unknown";
  try { return !(await rl.limit({ key: kind + ":" + ip })).success; } catch { return false; }
}

// ---- e-mail (Resend over HTTPS); without RESEND_API_KEY nothing is sent ----
function message(env, base, to, lang, link) {
  const m = verificationMail({ lang, link: base + "/verify?t=" + link, mascot: base + "/mascot.png", hours: VERIFY_TTL_HOURS });
  return { from: `${MAIL_NAME} <${env.MAIL_FROM || DEFAULT_MAIL_FROM}>`, to: [to], subject: m.subject, html: m.html, text: m.text };
}

async function resend(env, path, payload) {
  try {
    const r = await fetch("https://api.resend.com" + path, {
      method: "POST",
      headers: { authorization: "Bearer " + env.RESEND_API_KEY, "content-type": "application/json" },
      body: JSON.stringify(payload),
    });
    return r.ok;
  } catch { return false; }
}

// Takes `n` of the day's mails, all or none.
async function reserve(env, t, n) {
  if (n > MAILS_PER_DAY) return false;
  const r = await env.DB.prepare(
    "INSERT INTO mail_days (day, sent) VALUES (?1, ?2) ON CONFLICT(day) DO UPDATE SET sent = sent + ?2 WHERE sent + ?2 <= ?3")
    .bind(day(t), n, MAILS_PER_DAY).run();
  return r.meta.changes === 1;
}

const tokenFor = (env, hash) =>
  env.DB.prepare(
    "SELECT k.token_hash, k.account_id, k.verified_at, k.queued_at, k.choices, k.apply, a.email, a.locale, a.verified_at AS account_verified " +
    "FROM app_tokens k JOIN accounts a ON a.id = k.account_id WHERE k.token_hash = ?").bind(hash).first();
const tokenOf = async (env, token) => tokenFor(env, await sha256(token));
const choicesOf = (k) => { try { return JSON.parse(k.choices) || {}; } catch { return {}; } };

// A new link for one app token: "sent", "queued" (the day's cap), "failed" or "disabled" (no key). A link made for
// that token before stops working as soon as the new one is made.
async function sendLink(env, base, k, t) {
  if (env.RESEND_API_KEY && !(await reserve(env, t, 1))) {
    await env.DB.prepare("UPDATE app_tokens SET queued_at = ? WHERE token_hash = ?").bind(t, k.token_hash).run();
    return "queued";
  }
  const link = newToken();
  await env.DB.batch([
    env.DB.prepare("DELETE FROM verify_tokens WHERE app_token_hash = ?").bind(k.token_hash),
    env.DB.prepare("INSERT INTO verify_tokens (token_hash, account_id, created_at, expires_at, app_token_hash) VALUES (?, ?, ?, ?, ?)")
      .bind(await sha256(link), k.account_id, t, t + VERIFY_TTL_HOURS * 3600, k.token_hash),
    env.DB.prepare("UPDATE app_tokens SET queued_at = NULL WHERE token_hash = ?").bind(k.token_hash),
  ]);
  if (!env.RESEND_API_KEY) return "disabled";
  const lang = languageOf(choicesOf(k).locale || k.locale);
  return (await resend(env, "/emails", message(env, base, k.email, lang, link))) ? "sent" : "failed";
}

// The daily run's part: the mails the cap held back, oldest first, as many as today allows, in one call to Resend
// (its batch address) and a fixed number of queries, so the free plan's 50 a run are never near.
export async function sendQueue(env, t) {
  await env.DB.prepare("UPDATE app_tokens SET queued_at = NULL WHERE queued_at < ?").bind(t - QUEUE_KEEP_DAYS * DAY).run();
  if (!env.RESEND_API_KEY) return 0;
  const used = await env.DB.prepare("SELECT sent FROM mail_days WHERE day = ?").bind(day(t)).first();
  const room = Math.min(MAILS_PER_DAY - (used?.sent ?? 0), 100); // 100: the most Resend takes in one batch
  if (room <= 0) return 0;
  const due = (await env.DB.prepare(
    "SELECT k.token_hash, k.account_id, k.choices, a.email, a.locale FROM app_tokens k JOIN accounts a ON a.id = k.account_id " +
    "WHERE k.queued_at IS NOT NULL ORDER BY k.queued_at LIMIT ?").bind(room).all()).results;
  if (!due.length || !(await reserve(env, t, due.length))) return 0;
  const made = [];
  for (const k of due) {
    const link = newToken();
    made.push({ k, link, hash: await sha256(link) });
  }
  const rows = JSON.stringify(made.map((m) => ({ h: m.hash, a: m.k.account_id, k: m.k.token_hash })));
  const these = "(SELECT json_extract(value, '$.k') FROM json_each(?))";
  await env.DB.batch([
    env.DB.prepare("DELETE FROM verify_tokens WHERE app_token_hash IN " + these).bind(rows),
    env.DB.prepare(
      "INSERT INTO verify_tokens (token_hash, account_id, created_at, expires_at, app_token_hash) " +
      "SELECT json_extract(value, '$.h'), json_extract(value, '$.a'), ?, ?, json_extract(value, '$.k') FROM json_each(?)")
      .bind(t, t + VERIFY_TTL_HOURS * 3600, rows),
  ]);
  const base = env.PUBLIC_URL || PUBLIC_URL;
  const mails = made.map((m) => message(env, base, m.k.email, languageOf(choicesOf(m.k).locale || m.k.locale), m.link));
  if (!(await resend(env, "/emails/batch", mails))) return 0; // still queued: the next run tries again
  await env.DB.prepare("UPDATE app_tokens SET queued_at = NULL WHERE token_hash IN " + these).bind(rows).run();
  return made.length;
}

// The limits on asking for a new link, per app token and per address. null when one more is allowed (and counted),
// else which limit and how many seconds are left.
async function overLimit(env, tokenHash, accountId, t) {
  const since = (s) => env.DB.prepare(
    "SELECT COUNT(*) AS n, MIN(created_at) AS first FROM mail_requests WHERE (token_hash = ? OR account_id = ?) AND created_at > ?")
    .bind(tokenHash, accountId, t - s).first();
  const d = await since(DAY);
  if (d.n >= RESEND_PER_DAY) return { scope: "day", retry_after: d.first + DAY - t };
  const h = await since(3600);
  if (h.n >= RESEND_PER_HOUR) return { scope: "hour", retry_after: h.first + 3600 - t };
  await env.DB.prepare("INSERT INTO mail_requests (token_hash, account_id, created_at) VALUES (?, ?, ?)").bind(tokenHash, accountId, t).run();
  return null;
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
const consentRow = (env, purpose, value, version, t, where, key) =>
  env.DB.prepare(`INSERT INTO consents (account_id, purpose, value, text_version, source, created_at) SELECT id, ?, ?, ?, 'app', ? FROM accounts WHERE ${where} = ?`)
    .bind(purpose, value ? 1 : 0, version, t, key);

// The install row and one consent record each, for the account `where` = `key` finds (none: nothing is written).
function choiceStatements(env, c, t, where, key) {
  const stmts = [
    env.DB.prepare(`INSERT OR REPLACE INTO installs (install_id, account_id, counter_region, counter_consent, created_at) SELECT ?, id, ?, ?, ? FROM accounts WHERE ${where} = ?`)
      .bind(c.install_id, c.region, c.counter === null ? null : c.counter ? 1 : 0, t, key),
    consentRow(env, "terms", true, c.terms_version, t, where, key),
    consentRow(env, "notice", true, c.notice_version, t, where, key),
    consentRow(env, "marketing", c.marketing, c.notice_version, t, where, key),
  ];
  if (c.counter !== null) stmts.push(consentRow(env, "counter", c.counter, c.notice_version, t, where, key));
  return stmts;
}

// The account is made unverified and a link is mailed. An address already registered gets the same answer and a token
// of its own, which works only once the link mailed for it is pressed by whoever reads that address; until then
// nothing of that account changes and the token opens nothing.
async function signup(env, request, t) {
  const { v, err } = await readBody(request, {
    email: [is.email, true], install_id: [is.uuid, true], terms_version: [is.version, true], notice_version: [is.version, true],
    marketing_consent: [is.bool, true], counter_consent: [is.boolOrNull, true], counter_region: [is.region, true],
    app_version: [is.version, true], locale: [is.locale, true],
  });
  if (err) return err;
  const email = v.email.toLowerCase();
  const token = newToken(), tokenHash = await sha256(token);
  const choices = {
    install_id: v.install_id.toLowerCase(), region: v.counter_region, counter: v.counter_consent, marketing: v.marketing_consent,
    terms_version: v.terms_version, notice_version: v.notice_version, locale: v.locale,
  };
  await env.DB.batch([
    env.DB.prepare("INSERT OR IGNORE INTO accounts (email, token_hash, created_at, locale, app_version) VALUES (?, ?, ?, ?, ?)")
      .bind(email, tokenHash, t, v.locale, v.app_version),
    env.DB.prepare("INSERT INTO app_tokens (token_hash, account_id, created_at, choices, apply) SELECT ?, id, ?, ?, token_hash <> ? FROM accounts WHERE email = ?")
      .bind(tokenHash, t, JSON.stringify(choices), tokenHash, email),
    // only a new account matches its token_hash, so a known address writes nothing here
    ...choiceStatements(env, choices, t, "token_hash", tokenHash),
  ]);
  const k = await tokenFor(env, tokenHash);
  let mail = env.RESEND_API_KEY ? "sent" : "disabled";
  // a known address is mailed within the same limits as a resend, so nobody can flood it by signing up again
  if (!k.apply || !(await overLimit(env, tokenHash, k.account_id, t))) mail = await sendLink(env, new URL(request.url).origin, k, t);
  return json(200, { account_token: token, pending: true, mail });
}

const page = (status, lang, kind) =>
  new Response(verifyPage(lang, kind), { status, headers: { ...HEADERS, "content-type": "text/html; charset=utf-8" } });

// The e-mail's button. A link works once: pressed again after it worked, the page says so again and changes nothing.
async function verify(env, request, t) {
  const lang = languageAccepted(request.headers.get("accept-language"));
  const tok = new URL(request.url).searchParams.get("t") || "";
  if (!is.token(tok)) return page(400, lang, "gone");
  const h = await sha256(tok);
  const link = await env.DB.prepare("SELECT app_token_hash, used_at FROM verify_tokens WHERE token_hash = ?").bind(h).first();
  const k = link && (await tokenFor(env, link.app_token_hash));
  if (!k) return page(400, lang, "gone");
  if (link.used_at && k.verified_at) return page(200, lang, "ok");
  const used = await env.DB.prepare("UPDATE verify_tokens SET used_at = ? WHERE token_hash = ? AND used_at IS NULL AND expires_at > ?").bind(t, h, t).run();
  if (used.meta.changes !== 1) return page(400, lang, "gone");
  await env.DB.batch([
    env.DB.prepare("UPDATE app_tokens SET verified_at = ?, queued_at = NULL, choices = NULL WHERE token_hash = ?").bind(t, k.token_hash),
    env.DB.prepare("UPDATE accounts SET verified_at = ? WHERE verified_at IS NULL AND id = ?").bind(t, k.account_id),
    ...(k.apply && k.choices ? choiceStatements(env, choicesOf(k), t, "id", k.account_id) : []),
  ]);
  return page(200, lang, "ok");
}

// What the waiting app asks: verified, and then the attestation; else whether its mail is still held back or its
// link has run out.
async function status(env, request, t) {
  const { v, err } = await readBody(request, { account_token: [is.token, true] });
  if (err) return err;
  const k = await tokenOf(env, v.account_token);
  if (!k) return fail(401, "unknown_token");
  if (k.verified_at) {
    const a = await attestation(env, k.token_hash, t);
    return a ? json(200, { verified: true, attestation: a }) : fail(503, "no_key");
  }
  const queued = k.queued_at !== null;
  const live = await env.DB.prepare("SELECT 1 AS x FROM verify_tokens WHERE app_token_hash = ? AND used_at IS NULL AND expires_at > ?").bind(k.token_hash, t).first();
  const out = { verified: false, queued, expired: !queued && !live };
  if (!env.RESEND_API_KEY) out.mail = "disabled";
  return json(200, out);
}

async function resendMail(env, request, t) {
  const { v, err } = await readBody(request, { account_token: [is.token, true] });
  if (err) return err;
  const k = await tokenOf(env, v.account_token);
  if (!k) return fail(401, "unknown_token");
  if (k.verified_at) return fail(409, "already_verified");
  const over = await overLimit(env, k.token_hash, k.account_id, t);
  if (over) return json(429, { error: "resend_limit", ...over });
  return json(200, { ok: true, mail: await sendLink(env, new URL(request.url).origin, k, t) });
}

// A waiting app gives another address. An account that is only this app's is renamed; otherwise (the new address is
// registered, or someone else shares the old one) this token moves and nobody else's account is touched.
async function changeEmail(env, request, t) {
  const { v, err } = await readBody(request, { account_token: [is.token, true], email: [is.email, true] });
  if (err) return err;
  const k = await tokenOf(env, v.account_token);
  if (!k) return fail(401, "unknown_token");
  if (k.verified_at) return fail(409, "already_verified");
  const email = v.email.toLowerCase();
  const target = await env.DB.prepare("SELECT id FROM accounts WHERE email = ?").bind(email).first();
  const over = await overLimit(env, k.token_hash, target?.id ?? k.account_id, t);
  if (over) return json(429, { error: "resend_limit", ...over });
  if (email !== k.email) {
    const others = await env.DB.prepare("SELECT COUNT(*) AS n FROM app_tokens WHERE account_id = ? AND token_hash <> ?").bind(k.account_id, k.token_hash).first();
    const own = !k.account_verified && others.n === 0;
    const q = (sql, ...a) => env.DB.prepare(sql).bind(...a);
    const drop = q("DELETE FROM verify_tokens WHERE app_token_hash = ?", k.token_hash); // the link at the old address dies now
    if (own && !target) {
      await env.DB.batch([drop, q("UPDATE accounts SET email = ? WHERE id = ?", email, k.account_id)]);
    } else {
      await env.DB.batch([
        drop,
        q("INSERT OR IGNORE INTO accounts (email, token_hash, created_at, locale, app_version) SELECT ?, ?, ?, locale, app_version FROM accounts WHERE id = ?",
          email, await sha256(newToken()), t, k.account_id),
        q("UPDATE app_tokens SET account_id = (SELECT id FROM accounts WHERE email = ?), apply = 1 WHERE token_hash = ?", email, k.token_hash),
        q("UPDATE mail_requests SET account_id = (SELECT id FROM accounts WHERE email = ?) WHERE token_hash = ?", email, k.token_hash), // the count follows
        ...(own ? deleteAccountStatements(env, k.account_id, t) : []),
      ]);
    }
  }
  const now = await tokenFor(env, k.token_hash);
  return json(200, { ok: true, mail: await sendLink(env, new URL(request.url).origin, now, t) });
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

async function consent(env, request, t) {
  const { v, err } = await readBody(request, { account_token: [is.token, true], marketing_consent: [is.bool, false], counter_consent: [is.bool, false] });
  if (err) return err;
  if (!("marketing_consent" in v) && !("counter_consent" in v)) return fail(400, "invalid");
  const k = await tokenOf(env, v.account_token);
  if (!k) return fail(401, "unknown_token");
  if (!k.verified_at) return fail(403, "unverified");
  const acc = { id: k.account_id };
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

// A fresh attestation for a verified account that still exists.
async function attest(env, request, t) {
  const { v, err } = await readBody(request, { account_token: [is.token, true] });
  if (err) return err;
  const k = await tokenOf(env, v.account_token);
  if (!k) return fail(401, "unknown_token");
  if (!k.verified_at) return fail(403, "unverified");
  const a = await attestation(env, k.token_hash, t);
  return a ? json(200, { attestation: a }) : fail(503, "no_key");
}

// Deletes the e-mail, the install ids and the pings of the accounts `which` selects (a condition on an account id;
// `a` fills its placeholder). Marketing consent records stay without any id (see the constant). Set-based, so the
// number of queries does not grow with the number of accounts.
function deleteAccountStatements(env, id, t, which = "= ?", a = id) {
  const q = (sql, ...x) => env.DB.prepare(sql).bind(...x);
  return [
    q(`DELETE FROM pings WHERE install_id IN (SELECT install_id FROM installs WHERE account_id ${which})`, a),
    q(`DELETE FROM installs WHERE account_id ${which}`, a),
    q(`DELETE FROM verify_tokens WHERE account_id ${which}`, a),
    q(`DELETE FROM app_tokens WHERE account_id ${which}`, a),
    q(`DELETE FROM mail_requests WHERE account_id ${which}`, a),
    q(`DELETE FROM consents WHERE account_id ${which} AND purpose <> 'marketing'`, a),
    env.DB.prepare(`UPDATE consents SET account_id = NULL, account_deleted_at = ? WHERE account_id ${which}`).bind(t, a),
    q(`DELETE FROM accounts WHERE id ${which}`, a),
  ];
}

// The whole account, when this token proved the address or is the only one an unverified account has; else only the
// token (someone who signed up with another person's address can delete nothing of theirs).
async function remove(env, request, t) {
  const { v, err } = await readBody(request, { account_token: [is.token, true] });
  if (err) return err;
  const k = await tokenOf(env, v.account_token);
  if (!k) return fail(401, "unknown_token");
  const others = await env.DB.prepare("SELECT COUNT(*) AS n FROM app_tokens WHERE account_id = ? AND token_hash <> ?").bind(k.account_id, k.token_hash).first();
  const q = (sql) => env.DB.prepare(sql).bind(k.token_hash);
  await env.DB.batch(k.verified_at || (!k.account_verified && others.n === 0)
    ? deleteAccountStatements(env, k.account_id, t)
    : [q("DELETE FROM verify_tokens WHERE app_token_hash = ?"), q("DELETE FROM mail_requests WHERE token_hash = ?"), q("DELETE FROM app_tokens WHERE token_hash = ?")]);
  return json(200, { ok: true });
}

export async function purge(env, t) {
  const cut = t - UNVERIFIED_ACCOUNT_DAYS * DAY;
  const stale = "IN (SELECT id FROM accounts WHERE verified_at IS NULL AND created_at < ?)";
  const q = (sql, a) => env.DB.prepare(sql).bind(a);
  await env.DB.batch([
    ...deleteAccountStatements(env, null, t, stale, cut),
    q("DELETE FROM app_tokens WHERE verified_at IS NULL AND created_at < ?", cut), // never proved, on an account that stays
    q("DELETE FROM verify_tokens WHERE expires_at < ?", t),
    q("DELETE FROM mail_requests WHERE created_at < ?", t - DAY),
    q("DELETE FROM mail_days WHERE day < ?", day(t - 7 * DAY)),
    q("DELETE FROM pings WHERE last_seen < ?", day(t - PING_IDLE_DAYS * DAY)),
    q("DELETE FROM consents WHERE account_deleted_at IS NOT NULL AND account_deleted_at < ?", t - Math.round(MARKETING_RECORD_KEEP_YEARS * 365 * DAY)),
  ]);
}

// the daily run: the clean-up first, so nothing is mailed for an account it removes
export async function daily(env, t) {
  await purge(env, t);
  await sendQueue(env, t);
}

const mascot = () =>
  new Response(Uint8Array.from(atob(MASCOT_B64), (c) => c.charCodeAt(0)),
    { status: 200, headers: { "content-type": "image/png", "cache-control": "public, max-age=604800", "x-content-type-options": "nosniff" } });

const ROUTES = {
  "POST /signup": [signup, "strict"],
  "GET /verify": [verify, "strict"],
  "POST /status": [status, "status"],
  "POST /resend": [resendMail, "strict"],
  "POST /change-email": [changeEmail, "strict"],
  "POST /ping": [ping, "ping"],
  "POST /consent": [consent, "strict"],
  "POST /delete": [remove, "strict"],
  "POST /attest": [attest, "strict"],
};
const PATHS = new Set(Object.keys(ROUTES).map((r) => r.split(" ")[1]));

export async function handle(request, env, nowMs = Date.now()) {
  const url = new URL(request.url);
  if (request.method === "GET" && url.pathname === "/health") return json(200, { ok: true });
  const route = ROUTES[request.method + " " + url.pathname];
  if (request.method === "GET" && url.pathname === "/mascot.png") return mascot(); // mail apps fetch it
  if (!route) return fail(PATHS.has(url.pathname) ? 405 : 404, "not_found");
  // CORS stays closed: no Access-Control headers, and a browser request (it carries Origin) is refused.
  if (request.headers.get("origin")) return fail(403, "app_only");
  if (await limited(env, request, route[1])) return fail(429, "rate_limited");
  try { return await route[0](env, request, Math.floor(nowMs / 1000)); } catch { return fail(500, "server_error"); }
}

export default {
  fetch: (request, env) => handle(request, env),
  scheduled: (_event, env, ctx) => ctx.waitUntil(daily(env, Math.floor(Date.now() / 1000))),
};
