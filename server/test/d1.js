// A stand-in for D1 on node:sqlite, in memory: the tests never touch a real database.
import { DatabaseSync } from "node:sqlite";
import { readFileSync, readdirSync } from "node:fs";
import { fileURLToPath } from "node:url";
import path from "node:path";

class Stmt {
  constructor(db, sql, args = []) { this.db = db; this.sql = sql; this.args = args; }
  bind(...a) { return new Stmt(this.db, this.sql, a); }
  async first() { return this.db.prepare(this.sql).get(...this.args) ?? null; }
  async all() { return { results: this.db.prepare(this.sql).all(...this.args).map((r) => ({ ...r })) }; }
  async run() { return { success: true, meta: { changes: Number(this.db.prepare(this.sql).run(...this.args).changes) } }; }
}

export function makeDb() {
  const db = new DatabaseSync(":memory:");
  const dir = path.join(path.dirname(fileURLToPath(import.meta.url)), "..", "migrations");
  for (const f of readdirSync(dir).sort()) db.exec(readFileSync(path.join(dir, f), "utf8"));
  return {
    raw: db,
    prepare: (sql) => new Stmt(db, sql),
    async batch(stmts) { // all or nothing, like D1
      db.exec("BEGIN");
      try { const out = []; for (const s of stmts) out.push(await s.run()); db.exec("COMMIT"); return out; }
      catch (e) { db.exec("ROLLBACK"); throw e; }
    },
  };
}
