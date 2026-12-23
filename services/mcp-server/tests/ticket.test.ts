import assert from "node:assert/strict";
import { test } from "node:test";

import { Arrears, type Office } from "../src/office.ts";
import { draftTicket, TicketDraft } from "../src/ticket.ts";
import type { Caller } from "../src/token.ts";
import { arrears } from "./support.ts";

const manager: Caller = { sub: "MGR01", role: "manager", units: [] };
const resident: Caller = {
  sub: "R0495",
  role: "resident",
  units: ["CEM/B-03-04"],
};
const draft: TicketDraft = {
  building: "CEM",
  unit_id: "B-03-04",
  category: "plumbing",
  priority: "medium",
  summary: "The kitchen tap leaks.",
};
const found: Office = () =>
  Promise.resolve({ kind: "found", arrears: Arrears.parse(arrears()) });

test("the draft holds exactly what was asked", async () => {
  const result = await draftTicket(manager, draft, found);
  assert.deepEqual(result.structuredContent, draft);
});

test("the draft does not say what the unit owes", async () => {
  const result = await draftTicket(manager, draft, found);
  assert.ok(!JSON.stringify(result).includes("320.00"));
});

test("a resident cannot draft for another unit", async () => {
  const other = { ...draft, unit_id: "B-03-05" };
  const result = await draftTicket(resident, other, found);
  assert.equal(result.isError, true);
  assert.deepEqual(result.structuredContent, { error: "not_your_unit" });
});

test("a manager cannot draft for a unit that does not exist", async () => {
  const none: Office = () => Promise.resolve({ kind: "no_such_unit" });
  const result = await draftTicket(manager, draft, none);
  assert.deepEqual(result.structuredContent, { error: "no_such_unit" });
});

test("nothing is drafted while the office records cannot be read", async () => {
  const down: Office = () =>
    Promise.resolve({ kind: "unavailable", why: "TimeoutError" });
  const result = await draftTicket(manager, draft, down);
  assert.deepEqual(result.structuredContent, { error: "office_unavailable" });
});

for (const [name, change] of Object.entries({
  "no summary": { summary: "  " },
  "a long summary": { summary: "x".repeat(301) },
  "an unknown category": { category: "waiver" },
  "an unknown priority": { priority: "now" },
  "a status": { status: "approved" },
})) {
  test(`a draft with ${name} is refused`, () => {
    assert.equal(TicketDraft.safeParse({ ...draft, ...change }).success, false);
  });
}
