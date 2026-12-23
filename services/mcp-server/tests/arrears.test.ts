import assert from "node:assert/strict";
import { test } from "node:test";

import { describe, unitArrears } from "../src/arrears.ts";
import { Arrears, type Unit } from "../src/office.ts";
import type { Caller } from "../src/token.ts";
import { arrears, records } from "./support.ts";

const MINE: Unit = { building: "CEM", unit_id: "B-03-04" };
const manager: Caller = { sub: "MGR01", role: "manager", units: [] };
const resident: Caller = {
  sub: "R0030",
  role: "resident",
  units: ["CEM/B-03-04", "MER/A-04-02"],
};

function office() {
  const asked: Unit[] = [];
  const ask = records({
    arrears: (unit) => {
      asked.push(unit);
      return Promise.resolve({
        kind: "found",
        value: Arrears.parse(arrears({ ...unit })),
      });
    },
  });
  return { ask, asked };
}

test("a manager can read any unit", async () => {
  const result = await unitArrears(manager, MINE, office().ask);
  assert.equal(result.isError, undefined);
});

test("a resident can read each of their units", async () => {
  const { ask, asked } = office();
  const other: Unit = { building: "MER", unit_id: "A-04-02" };
  await unitArrears(resident, MINE, ask);
  await unitArrears(resident, other, ask);
  assert.deepEqual(asked, [MINE, other]);
});

test("the same unit number in another building is refused", async () => {
  const { ask, asked } = office();
  const unit: Unit = { building: "SER", unit_id: "B-03-04" };
  const result = await unitArrears(resident, unit, ask);
  assert.equal(result.isError, true);
  assert.deepEqual(asked, []);
});

test("a resident without units can read nothing", async () => {
  const nobody: Caller = { ...resident, units: [] };
  const result = await unitArrears(nobody, MINE, office().ask);
  assert.equal(result.isError, true);
});

test("a manager is told when a unit does not exist", async () => {
  const none = records({
    arrears: () => Promise.resolve({ kind: "no_such_unit" }),
  });
  const result = await unitArrears(manager, MINE, none);
  assert.deepEqual(result.content, [
    { type: "text", text: "There is no such unit." },
  ]);
});

const text = (change: Record<string, unknown>) =>
  describe(Arrears.parse(arrears(change)));

test("a balance without doubts does not say it may be wrong", () => {
  assert.equal(
    text({}),
    "Unit B-03-04, CEM: RM 320.00 owed.\nLast ledger entry: 2026-11-07.",
  );
});

test("a negative balance reads as paid in advance", () => {
  assert.match(text({ balance: "-320.00" }), /RM 320\.00 paid in advance/);
});

test("a zero balance reads as nothing owed", () => {
  assert.match(text({ balance: "0.00" }), /nothing owed/);
});

test("a left out row is in the text", () => {
  const row = { row_id: "CEM-00001", reasons: "missing amount" };
  assert.match(
    text({ left_out: [row] }),
    /may be wrong:\n- Row CEM-00001 is not counted: missing amount/,
  );
});

test("a possible duplicate is in the text", () => {
  const repeat = {
    entry_type: "payment",
    row_ids: ["CEM-02890", "CEM-02891"],
    extra: "320.00",
  };
  assert.match(
    text({ possible_duplicates: [repeat] }),
    /may be wrong:\n- The same payment .*CEM-02890, CEM-02891.*RM 320\.00/,
  );
});

test("rows that name no real unit are in the text", () => {
  assert.match(
    text({ left_out_rows_of_unknown_units: 45 }),
    /no real unit: 45/,
  );
});
