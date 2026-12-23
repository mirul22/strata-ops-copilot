import assert from "node:assert/strict";
import { test } from "node:test";

import { Arrears, type Ticket } from "../src/office.ts";
import { draftChange, draftTicket, Request } from "../src/ticket.ts";
import type { Caller } from "../src/token.ts";
import { arrears, records, ticket } from "./support.ts";

const manager: Caller = { sub: "MGR01", role: "manager", units: [] };
const resident: Caller = {
  sub: "R0495",
  role: "resident",
  units: ["CEM/B-03-04"],
};
const unit = { building: "CEM", unit_id: "B-03-04" } as const;
const create = {
  action: "create",
  ...unit,
  category: "plumbing",
  priority: "medium",
  summary: "The kitchen tap leaks.",
} as const;
const close = {
  action: "triage",
  ...unit,
  ticket_id: "2",
  status: "closed",
} as const;

const found = records({
  arrears: () =>
    Promise.resolve({ kind: "found", value: Arrears.parse(arrears()) }),
});
const withTickets = (...tickets: Record<string, unknown>[]) =>
  records({
    tickets: () =>
      Promise.resolve({ kind: "found", value: tickets as unknown as Ticket[] }),
  });
const none = () => Promise.resolve({ kind: "no_such_unit" } as const);
const down = () =>
  Promise.resolve({ kind: "unavailable", why: "TimeoutError" } as const);

test("a new draft holds exactly what was asked", async () => {
  const result = await draftTicket(manager, create, found);
  assert.deepEqual(result.structuredContent, create);
});

test("a new draft does not say what the unit owes", async () => {
  const result = await draftTicket(manager, create, found);
  assert.ok(!JSON.stringify(result).includes("320.00"));
});

test("a resident cannot draft for another unit", async () => {
  const other = { ...create, unit_id: "B-03-05" };
  const result = await draftTicket(resident, other, found);
  assert.equal(result.isError, true);
  assert.deepEqual(result.structuredContent, { error: "not_your_unit" });
});

test("a manager cannot draft for a unit that does not exist", async () => {
  const result = await draftTicket(manager, create, records({ arrears: none }));
  assert.deepEqual(result.structuredContent, { error: "no_such_unit" });
});

test("nothing is drafted while the office records cannot be read", async () => {
  const office = records({ arrears: down, tickets: down });
  const error = { error: "office_unavailable" };
  const ticketDraft = await draftTicket(manager, create, office);
  const change = await draftChange(manager, close, office);
  assert.deepEqual(ticketDraft.structuredContent, error);
  assert.deepEqual(change.structuredContent, error);
});

test("a change keeps the old values and what was not mentioned", async () => {
  const result = await draftChange(manager, close, withTickets(ticket()));
  assert.deepEqual(result.structuredContent, {
    action: "triage",
    ...unit,
    ticket_id: "2",
    before: { category: "lift", priority: "medium", status: "open" },
    after: { category: "lift", priority: "medium", status: "closed" },
  });
});

test("the text of a change names only what changes", async () => {
  const result = await draftChange(manager, close, withTickets(ticket()));
  assert.deepEqual(result.content, [
    {
      type: "text",
      text: "Draft only, nothing is saved: change ticket 2: status from open to closed",
    },
  ]);
});

test("a resident cannot change a ticket of their own unit", async () => {
  const result = await draftChange(resident, close, records({}));
  assert.equal(result.isError, true);
  assert.deepEqual(result.structuredContent, { error: "manager_only" });
});

for (const [name, tickets] of Object.entries({
  "the unit has none": [],
  "it has another number": [ticket({ ticket_id: "3" })],
  "it is an old office ticket": [ticket({ source: "office" })],
})) {
  test(`a ticket is not found when ${name}`, async () => {
    const result = await draftChange(manager, close, withTickets(...tickets));
    assert.deepEqual(result.structuredContent, { error: "no_such_ticket" });
  });
}

test("a change that changes nothing is refused", async () => {
  const closed = withTickets(ticket({ status: "closed" }));
  const result = await draftChange(manager, close, closed);
  assert.deepEqual(result.structuredContent, { error: "no_change" });
});

for (const [name, request] of Object.entries({
  "no summary": { ...create, summary: "  " },
  "a long summary": { ...create, summary: "x".repeat(301) },
  "an unknown category": { ...create, category: "waiver" },
  "an unknown priority": { ...create, priority: "now" },
  "a status on a new ticket": { ...create, status: "closed" },
  "the number of an old ticket": { ...close, ticket_id: "T0001" },
  "a new summary for a ticket": { ...close, summary: "x" },
  "an unknown status": { ...close, status: "approved" },
})) {
  test(`a request with ${name} is refused`, () => {
    assert.equal(Request.safeParse(request).success, false);
  });
}
