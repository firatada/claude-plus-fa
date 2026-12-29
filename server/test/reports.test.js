// The bug reports: POST /report (anyone, size-capped, rate-limited, daily and storage caps) and the maintainer's
// admin routes behind ADMIN_KEY. node:test on the in-memory D1 stand-in; no network.
import test from "node:test";
import assert from "node:assert/strict";
import { handle, purge, REPORT_MAX_BYTES, REPORT_IMAGE_MAX_BYTES, REPORTS_PER_DAY, REPORT_KEEP_DAYS,
  REPORT_STORE_MAX_BYTES, REPORT_TEXT_MAX } from "../src/worker.js";
import { makeDb } from "./d1.js";

const T0 = Date.UTC(2026, 11, 12, 12);
const BASE = "https://api.test";
const ADMIN = "k".repeat(43);
const PNG = (n = 64, fill = 7) => { const b = new Uint8Array(n).fill(fill); b.set([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]); return b; };

const headOf = (o = {}) => ({
  text: "Rename stuck after a refused save.", version: "1.11.0", windows: "Windows 10 Pro 22H2 (build 19045)",
  scale: "125 % display, 100 % text", log: "2026-12-12 10:00:00 rename 18ff8049 done", actions: ["click #gear", "key Escape"],
  images: [], ...o,
});
function body(head, pngs = []) {
  const h = new TextEncoder().encode(JSON.stringify(head));
  const out = new Uint8Array(4 + h.length + pngs.reduce((a, p) => a + p.length, 0));
  new DataView(out.buffer).setUint32(0, h.length);
  out.set(h, 4);
  let at = 4 + h.length;
  for (const p of pngs) { out.set(p, at); at += p.length; }
  return out;
}
function setup(extra = {}) {
  const env = { DB: makeDb(), ADMIN_KEY: ADMIN, ...extra };
  const call = async (method, path, { bytes, json, now = T0, headers = {} } = {}) => {
    const init = { method, headers: { ...headers } };
    if (bytes) { init.body = bytes; init.headers["content-type"] ??= "application/octet-stream"; }
    if (json) { init.body = JSON.stringify(json); init.headers["content-type"] ??= "application/json"; }
    const r = await handle(new Request(BASE + path, init), env, now);
    const buf = new Uint8Array(await r.arrayBuffer());
    let j = null; try { j = JSON.parse(new TextDecoder().decode(buf)); } catch {}
    return { status: r.status, json: j, buf, type: r.headers.get("content-type") };
  };
  const send = (head, pngs, o = {}) => call("POST", "/report", { bytes: body(head, pngs), ...o });
  const admin = (method, path, o = {}) => call(method, path, { ...o, headers: { authorization: "Bearer " + ADMIN, ...(o.headers || {}) } });
  return { env, call, send, admin };
}
const rows = (s, sql) => s.env.DB.raw.prepare(sql).all();

test("a report with its pictures is stored; the admin lists it, reads it, fetches each picture, and deletes it", async () => {
  const s = setup();
  const a = PNG(100, 1), b = PNG(300, 2);
  const head = headOf({ email: "ada@example.invalid", images: [{ name: "panel", masked: true, bytes: a.length }, { name: "reply", masked: false, bytes: b.length }] });
  const r = await s.send(head, [a, b]);
  assert.equal(r.status, 200);
  assert.equal(r.json.ok, true);
  const id = r.json.id;
  const list = await s.admin("GET", "/admin/reports");
  assert.deepEqual(list.json.reports.map((x) => x.id), [id]);
  const got = await s.admin("GET", "/admin/report?id=" + id);
  assert.equal(got.json.text, head.text);
  assert.equal(got.json.email, "ada@example.invalid");
  assert.deepEqual(got.json.images, head.images);
  assert.deepEqual(got.json.actions, head.actions);
  const p1 = await s.admin("GET", `/admin/image?id=${id}&i=1`);
  assert.equal(p1.type, "image/png");
  assert.deepEqual([...p1.buf], [...b]);
  assert.equal((await s.admin("GET", `/admin/image?id=${id}&i=2`)).status, 404);
  assert.equal((await s.admin("POST", "/admin/report-done", { json: { id } })).status, 200);
  assert.equal(rows(s, "SELECT * FROM reports").length, 0);
  assert.equal(rows(s, "SELECT * FROM report_images").length, 0);
});

test("the admin routes need the key: none set is 404, a wrong one 401, and the report stays", async () => {
  const s = setup();
  await s.send(headOf(), []);
  assert.equal((await s.call("GET", "/admin/reports")).status, 401);
  assert.equal((await s.call("GET", "/admin/reports", { headers: { authorization: "Bearer " + "x".repeat(43) } })).status, 401);
  assert.equal((await s.call("POST", "/admin/report-done", { json: { id: 1 }, headers: { authorization: "Bearer nope" } })).status, 401);
  assert.equal(rows(s, "SELECT * FROM reports").length, 1);
  const none = setup({ ADMIN_KEY: undefined });
  assert.equal((await none.call("GET", "/admin/reports", { headers: { authorization: "Bearer " + ADMIN } })).status, 404);
});

test("a key stored with a byte order mark still matches", async () => {
  const s = setup({ ADMIN_KEY: "﻿" + ADMIN + "\r\n" });
  assert.equal((await s.admin("GET", "/admin/reports")).status, 200);
});

test("malformed reports are refused and nothing is stored", async () => {
  const s = setup();
  const a = PNG(50);
  const bad = [
    body(headOf({ text: "   " })),                                                // empty words
    body(headOf({ text: "x".repeat(REPORT_TEXT_MAX + 1) })),                     // too long
    body(headOf({ extra: 1 })),                                                  // unknown key
    body(headOf({ email: "not an address" })),
    body(headOf({ images: [{ name: "terminal", masked: true, bytes: a.length }] }), [a]),   // not one of ours
    body(headOf({ images: [{ name: "panel", masked: true, bytes: a.length, path: "x" }] }), [a]),
    body(headOf({ images: [{ name: "panel", masked: true, bytes: a.length }, { name: "panel", masked: true, bytes: a.length }] }), [a, a]),
    body(headOf({ images: [{ name: "panel", masked: true, bytes: a.length + 1 }] }), [a]),  // sizes do not add up
    body(headOf({ images: [{ name: "panel", masked: true, bytes: 50 }] }), [new Uint8Array(50).fill(1)]),  // not a PNG
    body(headOf(), [a]),                                                         // bytes past the listed pictures
    new Uint8Array([0, 0, 0, 200, 1, 2]),                                        // head longer than the body
    new Uint8Array([0, 0, 0, 2, 0xff, 0xfe]),                                    // not UTF-8 JSON
  ];
  for (const b of bad) assert.equal((await s.call("POST", "/report", { bytes: b })).status, 400);
  assert.equal((await s.call("POST", "/report", { json: headOf() })).status, 415, "JSON is not the format");
  assert.equal(rows(s, "SELECT * FROM reports").length, 0);
  assert.equal(rows(s, "SELECT * FROM report_days").length, 0);
});

test("the size caps: a picture over its cap and a body over the report cap are refused", async () => {
  const s = setup();
  const big = PNG(REPORT_IMAGE_MAX_BYTES + 1);
  assert.equal((await s.send(headOf({ images: [{ name: "panel", masked: true, bytes: big.length }] }), [big])).status, 400);
  const huge = new Uint8Array(REPORT_MAX_BYTES + 1);
  assert.equal((await s.call("POST", "/report", { bytes: huge })).status, 413);
  assert.equal((await s.call("POST", "/report", { bytes: body(headOf()), headers: { "content-length": String(REPORT_MAX_BYTES + 1) } })).status, 413);
});

test("the daily cap counts every user's reports and resets the next UTC day", async () => {
  const s = setup();
  for (let i = 0; i < REPORTS_PER_DAY; i++) assert.equal((await s.send(headOf(), [])).status, 200);
  const over = await s.send(headOf(), []);
  assert.deepEqual([over.status, over.json.error], [503, "reports_day_limit"]);
  assert.equal((await s.send(headOf(), [], { now: T0 + 86400 * 1000 })).status, 200);
});

test("the storage cap: no new report once the waiting ones fill it", async () => {
  const s = setup();
  s.env.DB.raw.prepare("INSERT INTO reports (created_at, head, bytes) VALUES (?, '{}', ?)").run(T0 / 1000, REPORT_STORE_MAX_BYTES - 10);
  const r = await s.send(headOf(), []);
  assert.deepEqual([r.status, r.json.error], [503, "reports_full"]);
});

test("reports have their own rate limit, keyed by IP that is never stored", async () => {
  const keys = [];
  let n = 0;
  const s = setup({ RL_REPORT: { limit: async ({ key }) => { keys.push(key); return { success: ++n <= 2 }; } } });
  const go = () => s.send(headOf(), [], { headers: { "cf-connecting-ip": "203.0.113.7" } });
  assert.equal((await go()).status, 200);
  assert.equal((await go()).status, 200);
  assert.equal((await go()).status, 429);
  assert.deepEqual(keys, ["report:203.0.113.7", "report:203.0.113.7", "report:203.0.113.7"]);
  assert.doesNotMatch(JSON.stringify(rows(s, "SELECT * FROM reports")), /203\.0\.113/);
});

test("a browser cannot send one: a request with Origin is refused", async () => {
  const s = setup();
  const r = await s.send(headOf(), [], { headers: { origin: "https://evil.example" } });
  assert.equal(r.status, 403);
  assert.equal(rows(s, "SELECT * FROM reports").length, 0);
});

test("the daily run deletes reports older than REPORT_KEEP_DAYS with their pictures", async () => {
  const s = setup();
  const a = PNG(40);
  await s.send(headOf({ images: [{ name: "strip", masked: true, bytes: a.length }] }), [a]);
  await s.send(headOf(), [], { now: T0 + (REPORT_KEEP_DAYS - 1) * 86400 * 1000 });
  await purge(s.env, Math.floor(T0 / 1000) + REPORT_KEEP_DAYS * 86400 + 1);
  assert.equal(rows(s, "SELECT * FROM reports").length, 1);
  assert.equal(rows(s, "SELECT * FROM report_images").length, 0);
});

test("nothing of a report reaches the console", async () => {
  const s = setup();
  const logged = [], orig = { log: console.log, error: console.error, warn: console.warn };
  console.log = console.error = console.warn = (...a) => logged.push(a.join(" "));
  try { await s.send(headOf({ email: "ada@example.invalid", text: "secret words" }), []); } finally { Object.assign(console, orig); }
  assert.doesNotMatch(logged.join("\n"), /ada@|secret words/);
});
