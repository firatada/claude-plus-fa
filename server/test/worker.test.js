import test from "node:test";
import assert from "node:assert/strict";
import { handle, purge, VERIFY_TTL_HOURS, MARKETING_RECORD_KEEP_YEARS, UNVERIFIED_ACCOUNT_DAYS, RESEND_COOLDOWN_MINUTES, ATTEST_DAYS, DEFAULT_MAIL_FROM } from "../src/worker.js";
import { generateKeyPairSync, verify as edVerify, createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { makeDb } from "./d1.js";

const T0 = Date.UTC(2026, 11, 1, 12) ; // ms
const ID1 = "11111111-1111-4111-8111-111111111111";
const ID2 = "22222222-2222-4222-8222-222222222222";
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
  email: "Ada@Example.invalid", install_id: ID1, terms_version: "2026-12-01.1", notice_version: "2026-12-01.1",
  marketing_consent: false, counter_consent: true, counter_region: "eu", app_version: "1.6.0", locale: "tr-TR", ...o,
});
const rows = (env, sql, ...a) => env.DB.raw.prepare(sql).all(...a);
const verifyLink = (s) => new URL(JSON.parse(s.sent.at(-1).init.body).text.match(/https:\S+/)[0]);

const KEYS = generateKeyPairSync("ed25519");
const ATTEST_KEY = KEYS.privateKey.export({ type: "pkcs8", format: "der" }).toString("base64");
function opened(a) {
  const [body, sig] = a.split(".");
  assert.ok(edVerify(null, Buffer.from(body), KEYS.publicKey, Buffer.from(sig, "base64url")), "signature");
  return JSON.parse(Buffer.from(body, "base64url"));
}
const hashOf = (s) => createHash("sha256").update(s).digest("hex");

test("signup returns a signed attestation for its token, also for a known address", async () => {
  const s = setup({ ATTEST_KEY });
  const a = await s.call("POST", "/signup", signupBody());
  const b = await s.call("POST", "/signup", signupBody({ install_id: ID2 }), { now: T0 + 1000 });
  for (const r of [a, b]) {
    const p = opened(r.json.attestation);
    assert.equal(p.sub, hashOf(r.json.account_token));
    assert.equal(p.exp - p.iat, ATTEST_DAYS * 86400);
  }
  assert.equal(opened(a.json.attestation).iat, T0 / 1000);
  s.done();
});

test("attest renews for a known account only, and not after delete", async () => {
  const s = setup({ ATTEST_KEY });
  const token = (await s.call("POST", "/signup", signupBody())).json.account_token;
  const later = T0 + 5 * 86400000;
  const r = await s.call("POST", "/attest", { account_token: token }, { now: later });
  assert.equal(r.status, 200);
  assert.equal(opened(r.json.attestation).iat, later / 1000);
  assert.equal((await s.call("POST", "/attest", { account_token: "a".repeat(43) })).status, 401);
  await s.call("POST", "/delete", { account_token: token });
  assert.equal((await s.call("POST", "/attest", { account_token: token })).status, 401);
  s.done();
});

test("without the signing key there is no attestation", async () => {
  const s = setup();
  const r = await s.call("POST", "/signup", signupBody());
  assert.equal(r.json.attestation, null);
  assert.equal((await s.call("POST", "/attest", { account_token: r.json.account_token })).status, 503);
  s.done();
});

test("the sender is no-reply@mindcopy.me, in the code and in wrangler.toml", async () => {
  assert.equal(DEFAULT_MAIL_FROM, "no-reply@mindcopy.me");
  assert.match(readFileSync(new URL("../wrangler.toml", import.meta.url), "utf8"), /^MAIL_FROM = "no-reply@mindcopy\.me"/m);
  const s = setup({ RESEND_API_KEY: "re_test" });
  await s.call("POST", "/signup", signupBody());
  assert.equal(JSON.parse(s.sent[0].init.body).from, "no-reply@mindcopy.me");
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
  assert.equal(r.json.mail, "disabled");
  assert.equal(s.sent.length, 0);
  const [acc] = rows(s.env, "SELECT * FROM accounts");
  assert.equal(acc.email, "ada@example.invalid");
  assert.notEqual(acc.token_hash, r.json.account_token);
  assert.equal(acc.token_hash.length, 64);
  const c = rows(s.env, "SELECT purpose, value, text_version, source FROM consents ORDER BY id");
  assert.deepEqual(c.map((x) => [x.purpose, x.value, x.source]), [["terms", 1, "app"], ["notice", 1, "app"], ["marketing", 1, "app"], ["counter", 1, "app"]]);
  assert.equal(rows(s.env, "SELECT * FROM installs")[0].counter_consent, 1);
  assert.equal(rows(s.env, "SELECT * FROM verify_tokens").length, 1);
  assert.doesNotMatch(JSON.stringify(rows(s.env, "SELECT * FROM verify_tokens")), new RegExp(r.json.account_token));
  s.done();
});

test("signup with a key sends one mail through Resend, in both languages, without the assistant line", async () => {
  const s = setup({ RESEND_API_KEY: "re_test", MAIL_FROM: "no-reply@mail.example.invalid" });
  const r = await s.call("POST", "/signup", signupBody());
  assert.equal(r.json.mail, "sent");
  assert.equal(s.sent.length, 1);
  assert.equal(s.sent[0].url, "https://api.resend.com/emails");
  const m = JSON.parse(s.sent[0].init.body);
  assert.equal(m.from, "no-reply@mail.example.invalid");
  assert.deepEqual(m.to, ["ada@example.invalid"]);
  assert.match(m.text, /Confirm your e-mail/);
  assert.match(m.text, /doğrulayın/);
  assert.doesNotMatch(m.text, /yapay zek/);
  assert.equal(verifyLink(s).pathname, "/verify");
  s.done();
});

test("the same e-mail twice: same shape, nothing updated, no leak", async () => {
  const s = setup({ RESEND_API_KEY: "re_test" });
  const a = await s.call("POST", "/signup", signupBody({ marketing_consent: false }));
  const b = await s.call("POST", "/signup", signupBody({ email: "ADA@example.invalid", install_id: ID2, marketing_consent: true, counter_consent: false }), { now: T0 + 1000 });
  assert.equal(b.status, 200);
  assert.deepEqual(Object.keys(b.json), Object.keys(a.json));
  assert.equal(b.json.mail, a.json.mail);
  assert.notEqual(b.json.account_token, a.json.account_token);
  assert.equal(rows(s.env, "SELECT * FROM accounts").length, 1);
  assert.equal(rows(s.env, "SELECT * FROM installs").length, 1);
  assert.equal(rows(s.env, "SELECT * FROM consents WHERE purpose = 'marketing'")[0].value, 0);
  assert.equal(rows(s.env, "SELECT * FROM consents").length, 4);
  assert.equal(s.sent.length, 1, "inside the cooldown no second mail");
  // the second answer's token opens nothing
  const c = await s.call("POST", "/consent", { account_token: b.json.account_token, marketing_consent: true });
  assert.equal(c.status, 401);
  // after the cooldown an unverified address is mailed again
  await s.call("POST", "/signup", signupBody(), { now: T0 + (RESEND_COOLDOWN_MINUTES * 60 + 5) * 1000 });
  assert.equal(s.sent.length, 2);
  s.done();
});

test("verify: valid, reused, expired, malformed", async () => {
  const s = setup({ RESEND_API_KEY: "re_test" });
  await s.call("POST", "/signup", signupBody());
  const link = verifyLink(s);
  const ok = await s.call("GET", link.pathname + link.search, null, { now: T0 + 1000 });
  assert.equal(ok.status, 200);
  assert.match(ok.text, /Your e-mail is verified/);
  assert.match(ok.text, /E-postanız doğrulandı/);
  assert.ok(rows(s.env, "SELECT verified_at FROM accounts")[0].verified_at);
  const again = await s.call("GET", link.pathname + link.search, null, { now: T0 + 2000 });
  assert.equal(again.status, 400);
  // a second sign-up, link used after the expiry
  const s2 = setup({ RESEND_API_KEY: "re_test" });
  await s2.call("POST", "/signup", signupBody());
  const l2 = verifyLink(s2);
  const late = await s2.call("GET", l2.pathname + l2.search, null, { now: T0 + (VERIFY_TTL_HOURS * 3600 + 1) * 1000 });
  assert.equal(late.status, 400);
  assert.equal(rows(s2.env, "SELECT verified_at FROM accounts")[0].verified_at, null);
  assert.equal((await s.call("GET", "/verify?t=abc")).status, 400);
  assert.equal((await s.call("GET", "/verify")).status, 400);
  s.done(); s2.done();
});

test("ping gating: EU needs consent, other region passes, withdrawal refuses and deletes the row", async () => {
  const s = setup();
  const ping = (id, region, now = T0) => s.call("POST", "/ping", { install_id: id, app_version: "1.6.0", os: "Windows 10", region }, { now });
  // EU install without consent (counter_consent null)
  const noc = await s.call("POST", "/signup", signupBody({ counter_consent: null, counter_region: "eu" }));
  assert.equal((await ping(ID1, "eu")).status, 403);
  assert.equal((await ping(ID1, "other")).status, 403, "the recorded EU region still counts");
  assert.equal(rows(s.env, "SELECT * FROM pings").length, 0);
  // unknown install: EU refused, other accepted
  assert.equal((await ping(ID2, "eu")).status, 403);
  assert.equal((await ping(ID2, "other")).status, 200);
  assert.equal(rows(s.env, "SELECT * FROM pings").length, 1);
  // grant the counter
  assert.equal((await s.call("POST", "/consent", { account_token: noc.json.account_token, counter_consent: true })).status, 200);
  assert.equal((await ping(ID1, "eu", T0)).status, 200);
  assert.equal((await ping(ID1, "eu", T0 + 3 * 86400000)).status, 200);
  const p = rows(s.env, "SELECT * FROM pings WHERE install_id = ?", ID1)[0];
  assert.equal(p.first_seen, "2026-12-01");
  assert.equal(p.last_seen, "2026-12-04");
  assert.deepEqual(Object.keys(p).sort(), ["app_version", "first_seen", "install_id", "last_seen", "os", "region"]);
  // withdraw: refused from now on, the row is gone
  const w = await s.call("POST", "/consent", { account_token: noc.json.account_token, counter_consent: false });
  assert.equal(w.json.counter_consent, false);
  assert.equal(rows(s.env, "SELECT * FROM pings WHERE install_id = ?", ID1).length, 0);
  assert.equal((await ping(ID1, "eu")).status, 403);
  assert.equal((await ping(ID1, "other")).status, 403);
  // a non-EU install that withdrew is refused too
  const o = await s.call("POST", "/signup", signupBody({ email: "b@example.invalid", install_id: ID2, counter_consent: true, counter_region: "other" }));
  assert.equal((await ping(ID2, "other")).status, 200);
  await s.call("POST", "/consent", { account_token: o.json.account_token, counter_consent: false });
  assert.equal((await ping(ID2, "other")).status, 403);
  assert.equal(rows(s.env, "SELECT * FROM pings WHERE install_id = ?", ID2).length, 0);
  s.done();
});

test("consent change adds a new record and keeps the old; a repeat adds nothing", async () => {
  const s = setup();
  const r = await s.call("POST", "/signup", signupBody({ marketing_consent: false }));
  const tok = r.json.account_token;
  const a = await s.call("POST", "/consent", { account_token: tok, marketing_consent: true }, { now: T0 + 5000 });
  assert.deepEqual(a.json, { ok: true, marketing_consent: true, counter_consent: true });
  await s.call("POST", "/consent", { account_token: tok, marketing_consent: true });
  await s.call("POST", "/consent", { account_token: tok, marketing_consent: false }, { now: T0 + 9000 });
  const m = rows(s.env, "SELECT value, text_version FROM consents WHERE purpose = 'marketing' ORDER BY id");
  assert.deepEqual(m.map((x) => x.value), [0, 1, 0]);
  assert.equal(m[2].text_version, "2026-12-01.1");
  assert.equal((await s.call("POST", "/consent", { account_token: tok })).status, 400);
  assert.equal((await s.call("POST", "/consent", { account_token: "x".repeat(43), marketing_consent: true })).status, 401);
  s.done();
});

test("delete removes e-mail, installs and pings; only marketing records stay, with no id, and expire", async () => {
  const s = setup();
  const r = await s.call("POST", "/signup", signupBody({ marketing_consent: true }));
  await s.call("POST", "/ping", { install_id: ID1, app_version: "1.6.0", os: "Windows 10", region: "eu" });
  assert.equal(rows(s.env, "SELECT * FROM pings").length, 1);
  const d = await s.call("POST", "/delete", { account_token: r.json.account_token }, { now: T0 + 1000 });
  assert.equal(d.status, 200);
  for (const t of ["accounts", "installs", "pings", "verify_tokens"]) assert.equal(rows(s.env, `SELECT * FROM ${t}`).length, 0, t);
  const left = rows(s.env, "SELECT * FROM consents");
  assert.deepEqual(left.map((x) => [x.purpose, x.account_id]), [["marketing", null]]);
  assert.ok(left[0].account_deleted_at);
  assert.equal((await s.call("POST", "/delete", { account_token: r.json.account_token })).status, 401);
  // the clean-up drops the record after the retention
  await purge(s.env, Math.floor(T0 / 1000) + Math.round((MARKETING_RECORD_KEEP_YEARS * 365 + 2) * 86400));
  assert.equal(rows(s.env, "SELECT * FROM consents").length, 0);
  s.done();
});

test("clean-up deletes accounts never verified", async () => {
  const s = setup();
  await s.call("POST", "/signup", signupBody({ marketing_consent: true }));
  await purge(s.env, Math.floor(T0 / 1000) + (UNVERIFIED_ACCOUNT_DAYS + 1) * 86400);
  assert.equal(rows(s.env, "SELECT * FROM accounts").length, 0);
  assert.equal(rows(s.env, "SELECT * FROM installs").length, 0);
  s.done();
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
    signupBody({ install_id: "123" }),
    signupBody({ marketing_consent: "yes" }),
    signupBody({ counter_region: "us" }),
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
  assert.equal((await s.call("POST", "/ping", { install_id: ID1, app_version: "1", os: "<b>", region: "eu" })).status, 400);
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
