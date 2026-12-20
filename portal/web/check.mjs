import { PGlite } from "@electric-sql/pglite";
import fs from "node:fs";
import assert from "node:assert/strict";
const d = new PGlite();
const sql = (s) => d.exec(s);
const call = async (actor, op, p = {}) =>
  (
    await d.query("select public.eh_api($1,$2,$3) val", [
      actor,
      op,
      JSON.stringify({ key: crypto.randomUUID(), ...p }),
    ])
  ).rows[0].val;
try {
  await sql(
    "create schema storage; create table storage.buckets(id text,name text,public boolean,file_size_limit bigint,allowed_mime_types text[]);create role anon;create role authenticated;create role service_role;",
  );
  await sql(fs.readFileSync("../sql/001.sql", "utf8"));
  await sql("set role anon");
  await assert.rejects(call(1, "state"), /permission/);
  await sql(
    "reset role;insert into eh.users(id,roblox,role,faction) values(1,11,'owner',1),(2,22,'player',2);set role service_role",
  );
  await call(1, "cash", { amount: 2000000, note: "seed" });
  await call(1, "bonus", { target: 2, amount: 4000000, note: "test" });
  await assert.rejects(call(2, "withdraw", { amount: 1499999 }));
  let p = { amount: 1500000, key: crypto.randomUUID() };
  await call(2, "withdraw", p);
  await call(2, "withdraw", p);
  await assert.rejects(call(2, "withdraw", { amount: 1500000 }));
  assert.equal((await call(2, "state")).me.available, 2500000);
  await assert.rejects(call(2, "process", { id: 1, decision: "approved" }));
  await call(1, "process", { id: 1, decision: "rejected", note: "test" });
  assert.equal((await call(2, "state")).me.available, 4000000);
  await call(2, "withdraw", { amount: 1500000 });
  let id = (await call(2, "state")).requests[0].id;
  await call(1, "process", { id, decision: "approved" });
  await assert.rejects(call(1, "cash", { amount: -600000, note: "test" }));
  await call(1, "process", { id, decision: "paid" });
  await assert.rejects(call(1, "process", { id, decision: "paid" }));
  assert.equal((await call(2, "state")).me.balance, 2500000);
  await call(2, "start");
  await call(0, "presence", { id: 1, note: "offline" });
  await call(2, "stop", { id: 1, proof: "https://example.com" });
  await call(1, "check", { id: 1, decision: "approved" });
  await call(2, "report", {
    proof: "https://example.com",
    minutes: 30,
    note: "description",
  });
  await call(1, "review", { id: 1, decision: "approved", amount: 100 });
  await call(0, "tick");
  assert.equal((await call(1, "state")).budget.cash, 500000);
  await sql(
    "reset role;update eh.treasury set epoch=now()-interval '193 hours'; update eh.shifts set started=(select epoch from eh.treasury)+interval '191 hours',ended=(select epoch from eh.treasury)+interval '192 hours 30 minutes';set role service_role",
  );
  await call(0, "tick");
  await call(0, "tick");
  assert.equal((await call(2, "state")).me.balance, 2650100);
  await sql(
    "reset role;update eh.treasury set epoch=epoch-interval '192 hours';update eh.shifts set started=started-interval '192 hours',ended=ended-interval '192 hours';set role service_role",
  );
  await call(0, "tick");
  assert.equal((await call(2, "state")).me.balance, 2725100);
  await call(3, "state");
  await call(3, "challenge", { target: 33, note: "hash" });
  await call(3, "verify", { target: 33, note: "hash", name: "tester" });
  await call(1, "assign", { target: 3, id: 1 });
  assert.equal((await call(3, "state")).me.faction, 1);
  await call(1, "faction", { note: "TEST", amount: 12345 });
  console.log("PASS");
} catch (e) {
  console.error(e.message, e.where, e.position, e.internalQuery);
  process.exitCode = 1;
}
await d.close();
