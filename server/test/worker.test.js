import test from "node:test";
import assert from "node:assert/strict";
import { handle, purge, daily, sendQueue, VERIFY_TTL_HOURS, MARKETING_RECORD_KEEP_YEARS, UNVERIFIED_ACCOUNT_DAYS, ATTEST_DAYS, DEFAULT_MAIL_FROM,
  MAILS_PER_DAY, QUEUE_KEEP_DAYS, RESEND_PER_HOUR, RESEND_PER_DAY, PUBLIC_URL } from "../src/worker.js";
import { MAIL } from "../src/mail.js";
import { generateKeyPairSync, verify as edVerify, createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { makeDb } from "./d1.js";

const T0 = Date.UTC(2026, 11, 1, 12) ; // ms
const BASE = "https://api.test";

function setup(extra = {}) {
  const sent = [];
  const env = { DB: makeDb(), ...extra };
  const realFetch = globalThis.fetch;
  globalThis.fetch = async (url, init) => { sent.push({ url, init }); return new Response("{}", { status: 200 }); };
  const call = async (method, path, body, { now = T0, headers = {}, raw } = {}) => {
    const init = { method, headers: { "content-type": "application/json", ...headers } };
    if (method === "POST") init.body = raw ?? JSON.stringify(body);
    const r = await handle(new Request(BASE + path, init), env, now);
    const text = await r.text();
    let j; try { j = JSON.parse(text); } catch { j = null; }
    return { status: r.status, json: j, text };
  };
  return { env, sent, call, done: () => { globalThis.fetch = realFetch; } };
}
const signupBody = (o = {}) => ({
  email: "Ada@Example.invalid", terms_version: "2026-12-01.1", notice_version: "2026-12-01.1",
  marketing_consent: false, locale: "tr-TR", ...o,
});
const rows = (env, sql, ...a) => env.DB.raw.prepare(sql).all(...a);
const mailAt = (s, i = -1) => JSON.parse(s.sent.at(i).init.body);
const linkIn = (m) => new URL(m.text.match(/https:\S+/)[0]);
const verifyLink = (s, i = -1) => linkIn(mailAt(s, i));
const press = (s, link, o = {}) => s.call("GET", link.pathname + link.search, null, o);
const KEY = { RESEND_API_KEY: "re_test" };
const at = (seconds) => ({ now: T0 + seconds * 1000 });
const status = (s, token, o) => s.call("POST", "/status", { account_token: token }, o);
// signed up and the e-mail's button pressed
async function verified(s, body = signupBody(), o = {}) {
  const r = await s.call("POST", "/signup", body, o);
  assert.equal((await press(s, verifyLink(s), o)).status, 200);
  return r.json.account_token;
}

const KEYS = generateKeyPairSync("ed25519");
const ATTEST_KEY = KEYS.privateKey.export({ type: "pkcs8", format: "der" }).toString("base64");
function opened(a) {
  const [body, sig] = a.split(".");
  assert.ok(edVerify(null, Buffer.from(body), KEYS.publicKey, Buffer.from(sig, "base64url")), "signature");
  return JSON.parse(Buffer.from(body, "base64url"));
}
const hashOf = (s) => createHash("sha256").update(s).digest("hex");

test("signup is pending: no attestation, an unverified account, a link good for 24 hours", async () => {
  const s = setup({ ...KEY, ATTEST_KEY });
  const r = await s.call("POST", "/signup", signupBody());
  assert.deepEqual(Object.keys(r.json).sort(), ["account_token", "mail", "pending"]);
  assert.equal(r.json.pending, true);
  assert.equal(r.json.mail, "sent");
  assert.equal(rows(s.env, "SELECT verified_at FROM accounts")[0].verified_at, null);
  const [link] = rows(s.env, "SELECT * FROM verify_tokens");
  assert.equal(VERIFY_TTL_HOURS, 24);
  assert.equal(link.expires_at - link.created_at, 24 * 3600);
  assert.equal(link.token_hash, hashOf(verifyLink(s).searchParams.get("t")), "only the hash is kept");
  s.done();
});

test("an attestation only after the button was pressed", async () => {
  const s = setup({ ...KEY, ATTEST_KEY });
  const token = (await s.call("POST", "/signup", signupBody())).json.account_token;
  assert.deepEqual((await status(s, token)).json, { verified: false, queued: false, expired: false });
  const early = await s.call("POST", "/attest", { account_token: token });
  assert.deepEqual([early.status, early.json.error], [403, "unverified"]);
  assert.equal((await s.call("POST", "/consent", { account_token: token, marketing_consent: true })).status, 403);
  await press(s, verifyLink(s), at(60));
  const after = await status(s, token, at(61));
  assert.equal(after.json.verified, true);
  const p = opened(after.json.attestation);
  assert.equal(p.sub, hashOf(token));
  assert.equal(p.exp - p.iat, ATTEST_DAYS * 86400);
  const renewed = await s.call("POST", "/attest", { account_token: token }, at(5 * 86400));
  assert.equal(opened(renewed.json.attestation).iat, T0 / 1000 + 5 * 86400);
  assert.equal((await status(s, "a".repeat(43))).status, 401);
  assert.equal((await s.call("POST", "/attest", { account_token: "a".repeat(43) })).status, 401);
  await s.call("POST", "/delete", { account_token: token });
  assert.equal((await status(s, token)).status, 401);
  s.done();
});

test("without the signing key a verified account gets 503, not an attestation", async () => {
  const s = setup(KEY);
  const token = await verified(s);
  assert.equal((await status(s, token)).status, 503);
  assert.equal((await s.call("POST", "/attest", { account_token: token })).status, 503);
  s.done();
});

test("the sender is Field Agents <no-reply@news.firatada.com>, in the code and in wrangler.toml", async () => {
  assert.equal(DEFAULT_MAIL_FROM, "no-reply@news.firatada.com");
  assert.match(readFileSync(new URL("../wrangler.toml", import.meta.url), "utf8"), /^MAIL_FROM = "no-reply@news\.firatada\.com"/m);
  const s = setup(KEY);
  await s.call("POST", "/signup", signupBody());
  assert.equal(mailAt(s).from, "Field Agents <no-reply@news.firatada.com>");
  assert.equal(s.sent[0].url, "https://api.resend.com/emails");
  s.done();
});

test("the mail: HTML and plain text, one button, the URL, in the sign-up's language", async () => {
  for (const [locale, lang, email] of [["en-US", "en", "a@example.invalid"], ["tr-TR", "tr", "b@example.invalid"]]) {
    const s = setup(KEY);
    await s.call("POST", "/signup", signupBody({ locale, email }));
    const m = mailAt(s), w = MAIL[lang], link = linkIn(m).href;
    assert.equal(linkIn(m).pathname, "/verify");
    assert.deepEqual(m.to, [email]);
    assert.equal(m.subject, w.subject);
    assert.ok(m.text.includes(link) && m.text.includes(w.button) && m.text.includes("24"));
    assert.ok(m.html.includes(`lang="${lang}"`) && m.html.includes(w.heading) && m.html.includes(w.small(24)));
    assert.equal(w.lines.length, 2);
    const links = m.html.match(/<a\s[^>]*>/g);
    assert.equal(links.length, 1, "one link, and it is the button");
    assert.ok(links[0].includes(`href="${link}"`));
    assert.match(links[0], /background-color:#1b4df5/);
    assert.match(links[0], /text-decoration:none/);
    assert.match(m.html, new RegExp(`<v:roundrect href="${link.replace(/[?.]/g, "\\$&")}"`), "Outlook's button");
    assert.match(m.html, /<img src="https:\/\/api\.test\/mascot\.png" width="120" height="120" alt="Field Agents"/);
    assert.match(m.html, /prefers-color-scheme: dark/);
    const words = [w.subject, w.heading, ...w.lines, w.button, w.small(24)].join(" ");
    assert.doesNotMatch(words, /[—–]| - |simply/i);
    assert.doesNotMatch(m.html + m.text, /market|offer|pazarlama|fırsat/i);
    s.done();
  }
});

test("without RESEND_API_KEY everything is stored, nothing is sent and the answer says so", async () => {
  const s = setup({ ATTEST_KEY });
  const r = await s.call("POST", "/signup", signupBody());
  assert.equal(r.json.mail, "disabled");
  assert.equal(s.sent.length, 0);
  for (const t of ["accounts", "app_tokens", "verify_tokens"]) assert.equal(rows(s.env, `SELECT * FROM ${t}`).length, 1, t);
  assert.deepEqual((await status(s, r.json.account_token)).json, { verified: false, queued: false, expired: false, mail: "disabled" });
  assert.deepEqual((await s.call("POST", "/resend", { account_token: r.json.account_token })).json, { ok: true, mail: "disabled" });
  assert.equal(rows(s.env, "SELECT * FROM mail_days").length, 0);
  s.done();
});

test("health", async () => {
  const s = setup();
  const r = await s.call("GET", "/health");
  assert.deepEqual(r.json, { ok: true });
  s.done();
});

test("signup stores the account, lower-cased e-mail, hashed token and one record per consent", async () => {
  const s = setup();
  const r = await s.call("POST", "/signup", signupBody({ marketing_consent: true }));
  assert.equal(r.status, 200);
  assert.match(r.json.account_token, /^[A-Za-z0-9_-]{43}$/);
  const [acc] = rows(s.env, "SELECT * FROM accounts");
  assert.equal(acc.email, "ada@example.invalid");
  assert.notEqual(acc.token_hash, r.json.account_token);
  assert.equal(acc.token_hash.length, 64);
  const c = rows(s.env, "SELECT purpose, value, text_version, source FROM consents ORDER BY id");
  assert.deepEqual(c.map((x) => [x.purpose, x.value, x.source]), [["terms", 1, "app"], ["notice", 1, "app"], ["marketing", 1, "app"]]);
  assert.equal(rows(s.env, "SELECT * FROM verify_tokens").length, 1);
  assert.doesNotMatch(JSON.stringify(rows(s.env, "SELECT * FROM verify_tokens")), new RegExp(r.json.account_token));
  s.done();
});

test("a known address: same answer, nothing changes until its own link is pressed", async () => {
  const s = setup({ ...KEY, ATTEST_KEY });
  const first = await verified(s, signupBody({ marketing_consent: false }));
  const b = await s.call("POST", "/signup", signupBody({ email: "ADA@example.invalid", marketing_consent: true }), at(10));
  assert.deepEqual(Object.keys(b.json).sort(), ["account_token", "mail", "pending"]);
  assert.equal(b.json.mail, "sent");
  const second = b.json.account_token;
  assert.equal(rows(s.env, "SELECT * FROM accounts").length, 1);
  assert.equal(rows(s.env, "SELECT * FROM consents").length, 3);
  assert.equal((await status(s, second)).json.verified, false);
  assert.equal((await s.call("POST", "/consent", { account_token: second, marketing_consent: true })).status, 403);
  // deleting with the unproved token removes that token only
  const other = (await s.call("POST", "/signup", signupBody(), at(20))).json.account_token;
  assert.equal((await s.call("POST", "/delete", { account_token: other }, at(21))).status, 200);
  assert.equal((await status(s, first, at(22))).json.verified, true);
  // pressing the second's link: it works, and its own choices are recorded
  await press(s, verifyLink(s, -2), at(30));
  assert.equal((await status(s, second, at(31))).json.verified, true);
  assert.deepEqual(rows(s.env, "SELECT value FROM consents WHERE purpose = 'marketing' ORDER BY id").map((x) => x.value), [0, 1]);
  s.done();
});

test("signing up again with someone's address never opens it, and cannot flood it", async () => {
  const s = setup({ ...KEY, ATTEST_KEY });
  const stranger = (await s.call("POST", "/signup", signupBody())).json.account_token;
  const owner = (await s.call("POST", "/signup", signupBody(), at(10))).json.account_token;
  await press(s, verifyLink(s), at(20));
  assert.equal((await status(s, owner, at(21))).json.verified, true);
  assert.equal((await status(s, stranger, at(21))).json.verified, false, "the owner's press verifies the owner's token only");
  for (let i = 0; i < 10; i++) await s.call("POST", "/signup", signupBody(), at(30 + i));
  assert.ok(s.sent.length <= 1 + RESEND_PER_HOUR, `mails: ${s.sent.length}`);
  s.done();
});

test("verify: valid, reused, expired, malformed; the page in the browser's language with no link", async () => {
  const s = setup({ ...KEY, ATTEST_KEY });
  const token = (await s.call("POST", "/signup", signupBody())).json.account_token;
  const link = verifyLink(s);
  const ok = await press(s, link, { ...at(1), headers: { "accept-language": "en-GB,en;q=0.9" } });
  assert.equal(ok.status, 200);
  assert.match(ok.text, /Your e-mail is verified/);
  assert.match(ok.text, /You can go back to Field Agents\./);
  assert.match(ok.text, /<img src="\/mascot\.png"/);
  assert.doesNotMatch(ok.text, /<a\s|href=/);
  const when = rows(s.env, "SELECT verified_at FROM accounts")[0].verified_at;
  assert.equal(when, T0 / 1000 + 1);
  const again = await press(s, link, { ...at(50), headers: { "accept-language": "tr-TR,tr;q=0.9,en;q=0.8" } });
  assert.equal(again.status, 200);
  assert.match(again.text, /E-postanız doğrulandı/);
  assert.equal(rows(s.env, "SELECT verified_at FROM accounts")[0].verified_at, when, "a reused link changes nothing");
  assert.equal((await status(s, token)).json.verified, true);
  // expired
  const s2 = setup(KEY);
  const t2 = (await s2.call("POST", "/signup", signupBody())).json.account_token;
  const late = at(VERIFY_TTL_HOURS * 3600 + 1);
  assert.deepEqual((await status(s2, t2, late)).json, { verified: false, queued: false, expired: true });
  const gone = await press(s2, verifyLink(s2), late);
  assert.equal(gone.status, 400);
  assert.match(gone.text, /This link no longer works/);
  assert.equal(rows(s2.env, "SELECT verified_at FROM accounts")[0].verified_at, null);
  assert.equal((await s.call("GET", "/verify?t=abc")).status, 400);
  assert.equal((await s.call("GET", "/verify")).status, 400);
  assert.equal((await s.call("GET", "/verify?t=" + "a".repeat(43))).status, 400);
  s.done(); s2.done();
});

test("resend: a new link, the old one stops, 3 an hour and 6 a day", async () => {
  const s = setup({ ...KEY, ATTEST_KEY });
  const token = (await s.call("POST", "/signup", signupBody())).json.account_token;
  const old = verifyLink(s);
  const go = (sec) => s.call("POST", "/resend", { account_token: token }, at(sec));
  assert.equal(RESEND_PER_HOUR, 3);
  assert.equal(RESEND_PER_DAY, 6);
  for (const sec of [10, 20, 30]) assert.deepEqual((await go(sec)).json, { ok: true, mail: "sent" });
  assert.equal((await press(s, old, at(31))).status, 400, "the old link stopped working");
  const hour = await go(40);
  assert.equal(hour.status, 429);
  assert.deepEqual(hour.json, { error: "resend_limit", scope: "hour", retry_after: 3600 - 30 });
  for (const sec of [3700, 3710, 3720]) assert.equal((await go(sec)).status, 200);
  const dayFull = await go(7400);
  assert.deepEqual(dayFull.json, { error: "resend_limit", scope: "day", retry_after: 86400 - (7400 - 10) });
  assert.equal(s.sent.length, 7);
  assert.equal(rows(s.env, "SELECT * FROM verify_tokens").length, 1);
  await press(s, verifyLink(s), at(7500));
  assert.deepEqual([(await go(7600)).status, (await go(7600)).json.error], [409, "already_verified"]);
  assert.equal((await s.call("POST", "/resend", { account_token: "a".repeat(43) })).status, 401);
  s.done();
});

test("change-email: a new link to the new address, the old one dead, same limits, refused once verified", async () => {
  const s = setup({ ...KEY, ATTEST_KEY });
  const token = (await s.call("POST", "/signup", signupBody())).json.account_token;
  const old = verifyLink(s);
  const change = (email, sec) => s.call("POST", "/change-email", { account_token: token, email }, at(sec));
  assert.deepEqual((await change("New@Example.invalid", 10)).json, { ok: true, mail: "sent" });
  assert.deepEqual(mailAt(s).to, ["new@example.invalid"]);
  assert.deepEqual(rows(s.env, "SELECT email FROM accounts").map((x) => x.email), ["new@example.invalid"]);
  assert.equal((await press(s, old, at(11))).status, 400);
  assert.equal((await change("c@example.invalid", 20)).status, 200);
  assert.equal((await change("d@example.invalid", 30)).status, 200);
  const over = await change("e@example.invalid", 40);
  assert.deepEqual([over.status, over.json.scope], [429, "hour"]);
  assert.equal((await s.call("POST", "/resend", { account_token: token }, at(41))).status, 429, "one limit for both");
  assert.equal((await change("not-an-address", 50)).status, 400);
  await press(s, verifyLink(s), at(60));
  const done = await change("f@example.invalid", 4000);
  assert.deepEqual([done.status, done.json.error], [409, "already_verified"]);
  assert.deepEqual(rows(s.env, "SELECT email FROM accounts").map((x) => x.email), ["d@example.invalid"]);
  s.done();
});

test("change-email to an address that has an account touches nothing of it", async () => {
  const s = setup({ ...KEY, ATTEST_KEY });
  const theirs = await verified(s, signupBody({ email: "them@example.invalid", marketing_consent: false }));
  const mine = (await s.call("POST", "/signup", signupBody({ email: "typo@example.invalid", marketing_consent: true }), at(5))).json.account_token;
  const r = await s.call("POST", "/change-email", { account_token: mine, email: "them@example.invalid" }, at(10));
  assert.deepEqual(r.json, { ok: true, mail: "sent" });
  assert.deepEqual(rows(s.env, "SELECT email FROM accounts").map((x) => x.email), ["them@example.invalid"], "the mistyped account is gone");
  assert.equal((await status(s, mine, at(11))).json.verified, false);
  assert.equal((await status(s, theirs, at(11))).json.verified, true);
  await press(s, verifyLink(s), at(20));
  assert.equal((await status(s, mine, at(21))).json.verified, true);
  assert.equal(rows(s.env, "SELECT * FROM consents WHERE purpose = 'terms'").length, 2);
  s.done();
});

test("the daily cap: over it sign-up still works, the mail waits for the daily run, three days at most", async () => {
  assert.equal(MAILS_PER_DAY, 90);
  const s = setup({ ...KEY, ATTEST_KEY });
  s.env.DB.raw.prepare("INSERT INTO mail_days (day, sent) VALUES ('2026-12-01', ?)").run(MAILS_PER_DAY - 1);
  const a = await s.call("POST", "/signup", signupBody({ email: "a@example.invalid" }));
  assert.equal(a.json.mail, "sent");
  const b = await s.call("POST", "/signup", signupBody({ email: "b@example.invalid", locale: "tr-TR" }), at(1));
  const c = await s.call("POST", "/signup", signupBody({ email: "c@example.invalid", locale: "en" }), at(2));
  assert.deepEqual([b.status, b.json.mail, c.json.mail], [200, "queued", "queued"]);
  assert.equal(s.sent.length, 1);
  assert.deepEqual((await status(s, b.json.account_token, at(3))).json, { verified: false, queued: true, expired: false });
  assert.equal(rows(s.env, "SELECT * FROM mail_days")[0].sent, MAILS_PER_DAY);
  await daily(s.env, T0 / 1000 + 4); // the same day: no room
  assert.equal(s.sent.length, 1);
  await daily(s.env, T0 / 1000 + 86400);
  assert.equal(s.sent.length, 2, "one call to Resend for all of them");
  assert.equal(s.sent[1].url, "https://api.resend.com/emails/batch");
  const batch = mailAt(s);
  assert.deepEqual(batch.map((m) => m.to[0]), ["b@example.invalid", "c@example.invalid"]);
  assert.deepEqual(batch.map((m) => m.subject), [MAIL.tr.subject, MAIL.en.subject]);
  assert.ok(linkIn(batch[0]).href.startsWith(PUBLIC_URL + "/verify?t="));
  assert.deepEqual((await status(s, b.json.account_token, at(86401))).json, { verified: false, queued: false, expired: false });
  assert.equal((await press(s, linkIn(batch[0]), at(86402))).status, 200);
  assert.equal((await status(s, b.json.account_token, at(86403))).json.verified, true);
  // dropped after three days without room
  const d = setup({ ...KEY });
  d.env.DB.raw.prepare("INSERT INTO mail_days (day, sent) VALUES ('2026-12-01', ?)").run(MAILS_PER_DAY);
  const q = (await d.call("POST", "/signup", signupBody())).json.account_token;
  await sendQueue(d.env, T0 / 1000 + QUEUE_KEEP_DAYS * 86400 + 5);
  assert.equal(d.sent.length, 0);
  assert.deepEqual((await status(d, q, at(QUEUE_KEEP_DAYS * 86400 + 6))).json, { verified: false, queued: false, expired: true });
  s.done(); d.done();
});

test("a batch Resend refuses stays queued for the next run", async () => {
  const s = setup(KEY);
  s.env.DB.raw.prepare("INSERT INTO mail_days (day, sent) VALUES ('2026-12-01', ?)").run(MAILS_PER_DAY);
  await s.call("POST", "/signup", signupBody());
  globalThis.fetch = async () => new Response("{}", { status: 500 });
  assert.equal(await sendQueue(s.env, T0 / 1000 + 86400), 0);
  assert.equal(rows(s.env, "SELECT * FROM app_tokens WHERE queued_at IS NOT NULL").length, 1);
  s.done();
});

test("a key stored with a byte order mark and a newline is sent clean", async () => {
  const s = setup({ RESEND_API_KEY: "\uFEFFre_test\r\n" });
  try {
    assert.equal((await s.call("POST", "/signup", signupBody())).json.mail, "sent");
    assert.equal(s.sent.at(-1).init.headers.authorization, "Bearer re_test");
  } finally { s.done(); }
});

test("a mail that fails says why, without the key or the address", async () => {
  const s = setup(KEY);
  const logged = [], log = console.log;
  console.log = (...a) => logged.push(a.join(" "));
  try {
    globalThis.fetch = async () => new Response(JSON.stringify({ name: "validation_error", message: "API key re_test is invalid for ada@example.invalid" }), { status: 400 });
    const a = (await s.call("POST", "/signup", signupBody())).json;
    assert.deepEqual([a.mail, a.mail_reason], ["failed", "resend_400_validation_error"]);
    globalThis.fetch = async () => { throw new TypeError("bad header Bearer re_test"); };
    const b = (await s.call("POST", "/resend", { account_token: a.account_token })).json;
    assert.deepEqual([b.mail, b.mail_reason], ["failed", "fetch_TypeError"]);
    assert.equal(logged.length, 2);
    assert.doesNotMatch(logged.join(" "), /re_test|example/);
  } finally { console.log = log; s.done(); }
});

test("the mascot comes from the Worker: a 240 px PNG, cached", async () => {
  const s = setup();
  const r = await handle(new Request(BASE + "/mascot.png"), s.env, T0);
  assert.equal(r.status, 200);
  assert.equal(r.headers.get("content-type"), "image/png");
  assert.match(r.headers.get("cache-control"), /max-age=\d{5,}/);
  const b = Buffer.from(await r.arrayBuffer());
  assert.equal(b.subarray(1, 4).toString(), "PNG");
  assert.equal(b.readUInt32BE(16), 240);
  assert.ok(b.length < 60000);
  s.done();
});

test("there is no counter: /ping is 404, its fields are refused, /consent takes marketing only", async () => {
  const s = setup();
  assert.equal((await s.call("POST", "/ping", { install_id: "x", app_version: "1", os: "Windows 10", region: "eu" })).status, 404);
  assert.equal((await s.call("GET", "/ping")).status, 404);
  for (const old of [{ install_id: "11111111-1111-4111-8111-111111111111" }, { counter_consent: true }, { counter_region: "eu" }, { app_version: "1.6.0" }])
    assert.equal((await s.call("POST", "/signup", signupBody(old))).status, 400, JSON.stringify(old));
  const token = (await s.call("POST", "/signup", signupBody())).json.account_token;
  s.env.DB.raw.exec("UPDATE app_tokens SET verified_at = 1");
  assert.equal((await s.call("POST", "/consent", { account_token: token, counter_consent: true })).status, 400);
  const tables = rows(s.env, "SELECT name FROM sqlite_master WHERE type = 'table'").map((x) => x.name);
  assert.ok(!tables.includes("pings") && !tables.includes("installs"), tables.join());
  s.done();
});

test("the counter's migration applies to a database holding the old data and keeps the rest", async () => {
  const { DatabaseSync } = await import("node:sqlite");
  const db = new DatabaseSync(":memory:");
  const sql = (f) => readFileSync(new URL("../migrations/" + f, import.meta.url), "utf8");
  db.exec(sql("0001_init.sql"));
  db.exec(sql("0002_verify_before_use.sql"));
  db.exec("INSERT INTO accounts (email, token_hash, created_at, locale, app_version) VALUES ('a@example.invalid', 'h1', 5, 'tr-TR', '1.5.0')");
  db.exec("INSERT INTO installs VALUES ('i1', 1, 'eu', 1, 5)");
  db.exec("INSERT INTO pings VALUES ('i1', '2026-12-01', '2026-12-01', '1.5.0', 'Windows 10', 'eu')");
  for (const p of ["terms", "notice", "marketing", "counter"]) db.exec(`INSERT INTO consents (account_id, purpose, value, text_version, source, created_at) VALUES (1, '${p}', 1, 'v', 'app', 5)`);
  db.prepare("INSERT INTO app_tokens (token_hash, account_id, created_at, choices) VALUES ('h1', 1, 5, ?)")
    .run(JSON.stringify({ install_id: "i1", region: "eu", counter: true, marketing: true, terms_version: "v", notice_version: "v", locale: "tr-TR" }));
  db.exec(sql("0003_drop_counter.sql"));
  assert.deepEqual(db.prepare("SELECT name FROM sqlite_master WHERE type = 'table' AND name IN ('pings', 'installs')").all(), []);
  assert.deepEqual(db.prepare("PRAGMA table_info(accounts)").all().map((c) => c.name), ["id", "email", "token_hash", "created_at", "verified_at", "locale"]);
  assert.deepEqual(db.prepare("SELECT purpose FROM consents ORDER BY id").all().map((c) => c.purpose), ["terms", "notice", "marketing"]);
  assert.deepEqual(Object.keys(JSON.parse(db.prepare("SELECT choices FROM app_tokens").get().choices)).sort(), ["locale", "marketing", "notice_version", "terms_version"]);
  assert.equal(db.prepare("SELECT email FROM accounts").get().email, "a@example.invalid");
});

test("consent change adds a new record and keeps the old; a repeat adds nothing", async () => {
  const s = setup();
  const r = await s.call("POST", "/signup", signupBody({ marketing_consent: false }));
  const tok = r.json.account_token;
  s.env.DB.raw.exec("UPDATE app_tokens SET verified_at = 1");
  const a = await s.call("POST", "/consent", { account_token: tok, marketing_consent: true }, { now: T0 + 5000 });
  assert.deepEqual(a.json, { ok: true, marketing_consent: true });
  await s.call("POST", "/consent", { account_token: tok, marketing_consent: true });
  await s.call("POST", "/consent", { account_token: tok, marketing_consent: false }, { now: T0 + 9000 });
  const m = rows(s.env, "SELECT value, text_version FROM consents WHERE purpose = 'marketing' ORDER BY id");
  assert.deepEqual(m.map((x) => x.value), [0, 1, 0]);
  assert.equal(m[2].text_version, "2026-12-01.1");
  assert.equal((await s.call("POST", "/consent", { account_token: tok })).status, 400);
  assert.equal((await s.call("POST", "/consent", { account_token: "x".repeat(43), marketing_consent: true })).status, 401);
  s.done();
});

test("delete removes the e-mail and its records; only marketing records stay, with no id, and expire", async () => {
  const s = setup();
  const r = await s.call("POST", "/signup", signupBody({ marketing_consent: true }));
  const d = await s.call("POST", "/delete", { account_token: r.json.account_token }, { now: T0 + 1000 });
  assert.equal(d.status, 200);
  for (const t of ["accounts", "verify_tokens", "app_tokens", "mail_requests"]) assert.equal(rows(s.env, `SELECT * FROM ${t}`).length, 0, t);
  const left = rows(s.env, "SELECT * FROM consents");
  assert.deepEqual(left.map((x) => [x.purpose, x.account_id]), [["marketing", null]]);
  assert.ok(left[0].account_deleted_at);
  assert.equal((await s.call("POST", "/delete", { account_token: r.json.account_token })).status, 401);
  // the clean-up drops the record after the retention
  await purge(s.env, Math.floor(T0 / 1000) + Math.round((MARKETING_RECORD_KEEP_YEARS * 365 + 2) * 86400));
  assert.equal(rows(s.env, "SELECT * FROM consents").length, 0);
  s.done();
});

test("the daily run deletes accounts unverified for 7 days, with their data, and expired links", async () => {
  const s = setup({ ...KEY, ATTEST_KEY });
  assert.equal(UNVERIFIED_ACCOUNT_DAYS, 7);
  const kept = await verified(s, signupBody({ email: "kept@example.invalid" }));
  const waiting = (await s.call("POST", "/signup", signupBody({ email: "never@example.invalid", marketing_consent: true }))).json.account_token;
  await s.call("POST", "/resend", { account_token: waiting }, at(10));
  const joined = (await s.call("POST", "/signup", signupBody({ email: "kept@example.invalid" }), at(20))).json.account_token;
  await daily(s.env, T0 / 1000 + 6 * 86400);
  assert.equal(rows(s.env, "SELECT * FROM accounts").length, 2, "not before the 7 days are over");
  assert.equal(rows(s.env, "SELECT * FROM verify_tokens").length, 0, "expired links are dropped");
  await daily(s.env, T0 / 1000 + 8 * 86400);
  assert.deepEqual(rows(s.env, "SELECT email FROM accounts").map((x) => x.email), ["kept@example.invalid"]);
  assert.equal(rows(s.env, "SELECT * FROM app_tokens").length, 1);
  assert.equal(rows(s.env, "SELECT * FROM mail_requests").length, 0);
  assert.deepEqual(rows(s.env, "SELECT purpose FROM consents WHERE account_id IS NULL").map((x) => x.purpose), ["marketing"]);
  const late = at(8 * 86400 + 1);
  assert.equal((await status(s, waiting, late)).status, 401);
  assert.equal((await status(s, joined, late)).status, 401);
  assert.equal((await status(s, kept, late)).json.verified, true);
  s.done();
});

test("the status poll has its own limit", async () => {
  const keys = [];
  const s = setup({ RL_STRICT: { limit: async () => ({ success: false }) }, RL_STATUS: { limit: async ({ key }) => { keys.push(key); return { success: true }; } } });
  assert.equal((await status(s, "a".repeat(43), { headers: { "cf-connecting-ip": "203.0.113.9" } })).status, 401);
  assert.deepEqual(keys, ["status:203.0.113.9"]);
  s.done();
});

test("accounts from before verification keep their token, unverified", async () => {
  const { DatabaseSync } = await import("node:sqlite");
  const db = new DatabaseSync(":memory:");
  const sql = (f) => readFileSync(new URL("../migrations/" + f, import.meta.url), "utf8");
  db.exec(sql("0001_init.sql"));
  db.exec("INSERT INTO accounts (email, token_hash, created_at) VALUES ('a@example.invalid', 'h1', 5)");
  db.exec("INSERT INTO verify_tokens (token_hash, account_id, created_at, expires_at) VALUES ('v1', 1, 5, 9)");
  db.exec(sql("0002_verify_before_use.sql"));
  assert.deepEqual({ ...db.prepare("SELECT token_hash, account_id, verified_at FROM app_tokens").get() }, { token_hash: "h1", account_id: 1, verified_at: null });
  assert.equal(db.prepare("SELECT app_token_hash FROM verify_tokens").get().app_token_hash, "h1");
});

test("rate limit answers 429 and the IP goes only to the limiter", async () => {
  const keys = [];
  let n = 0;
  const s = setup({ RL_STRICT: { limit: async ({ key }) => { keys.push(key); return { success: ++n <= 2 }; } } });
  const go = () => s.call("POST", "/signup", signupBody(), { headers: { "cf-connecting-ip": "203.0.113.9" } });
  assert.equal((await go()).status, 200);
  assert.equal((await go()).status, 200);
  assert.equal((await go()).status, 429);
  assert.deepEqual(keys, ["strict:203.0.113.9", "strict:203.0.113.9", "strict:203.0.113.9"]);
  assert.doesNotMatch(JSON.stringify(rows(s.env, "SELECT * FROM accounts")), /203\.0\.113/);
  s.done();
});

test("malformed input is refused", async () => {
  const s = setup();
  const bad = [
    signupBody({ email: "not-an-email" }),
    signupBody({ marketing_consent: "yes" }),
    signupBody({ locale: "x" }),
    signupBody({ extra: 1 }),
    (({ email, ...rest }) => rest)(signupBody()),
    [],
    "text",
  ];
  for (const b of bad) assert.equal((await s.call("POST", "/signup", b)).status, 400, JSON.stringify(b));
  assert.equal((await s.call("POST", "/signup", null, { raw: "{not json" })).status, 400);
  assert.equal((await s.call("POST", "/signup", signupBody({ locale: "x".repeat(3000) }))).status, 413);
  assert.equal((await s.call("POST", "/signup", signupBody(), { headers: { "content-type": "text/plain" } })).status, 415);
  assert.equal((await s.call("GET", "/signup")).status, 405);
  assert.equal((await s.call("POST", "/nope", {})).status, 404);
  assert.equal(rows(s.env, "SELECT * FROM accounts").length, 0);
  s.done();
});

test("CORS is closed: a browser request is refused and no Access-Control header is ever sent", async () => {
  const s = setup();
  assert.equal((await s.call("POST", "/signup", signupBody(), { headers: { origin: "https://evil.invalid" } })).status, 403);
  const r = await handle(new Request(BASE + "/health"), s.env, T0);
  assert.equal(r.headers.get("access-control-allow-origin"), null);
  assert.equal(rows(s.env, "SELECT * FROM accounts").length, 0);
  s.done();
});

test("no e-mail or token reaches the console", async () => {
  const s = setup({ RESEND_API_KEY: "re_test" });
  const logged = [];
  const orig = { log: console.log, error: console.error, warn: console.warn };
  console.log = console.error = console.warn = (...a) => logged.push(a.join(" "));
  try { await s.call("POST", "/signup", signupBody()); await s.call("GET", "/verify?t=" + "a".repeat(43)); } finally { Object.assign(console, orig); }
  assert.deepEqual(logged, []);
  s.done();
});

test("the release zip leaves server/ out", async () => {
  const { readFileSync } = await import("node:fs");
  const src = readFileSync(new URL("../../tools/release.py", import.meta.url), "utf8");
  assert.match(src, /ALWAYS\s*=/);
  assert.doesNotMatch(src.match(/ALWAYS\s*=[^\n]*(\n[^\n]*){0,6}/)[0], /server/);
  const man = readFileSync(new URL("../../agent-panel-update.py", import.meta.url), "utf8");
  assert.doesNotMatch(man.match(/MANIFEST\s*=[\s\S]*?\n\]/)?.[0] ?? "", /server\//);
});
