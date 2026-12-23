import type { CallToolResult, McpServer } from "@modelcontextprotocol/server";

import { log } from "./log.ts";
import { Arrears, Unit, type Office } from "./office.ts";
import { mayUse, officeUnavailable, unitRefused } from "./refusals.ts";
import { Caller } from "./token.ts";

const DESCRIPTION =
  "What one unit owes the management office, with every reason to doubt the number. " +
  "Always pass the doubts on together with the balance.";

export function addArrearsTool(server: McpServer, office: Office): void {
  server.registerTool(
    "get_unit_arrears",
    {
      description: DESCRIPTION,
      inputSchema: Unit,
      outputSchema: Arrears,
      annotations: { readOnlyHint: true },
    },
    async (unit, context) => {
      const caller = Caller.parse(context.http?.authInfo?.extra);
      return unitArrears(caller, unit, office);
    },
  );
}

export async function unitArrears(
  caller: Caller,
  unit: Unit,
  office: Office,
): Promise<CallToolResult> {
  if (!mayUse(caller, unit)) {
    log("arrears", { user: caller.sub, result: "denied" });
    return unitRefused(caller);
  }
  const reply = await office.arrears(unit);
  switch (reply.kind) {
    case "found":
      log("arrears", { user: caller.sub, result: "found" });
      return {
        content: [{ type: "text", text: describe(reply.value) }],
        structuredContent: reply.value,
      };
    case "no_such_unit":
      log("arrears", { user: caller.sub, result: "no_such_unit" });
      return unitRefused(caller);
    case "unavailable":
      log("arrears", {
        user: caller.sub,
        result: "unavailable",
        why: reply.why,
      });
      return officeUnavailable();
  }
}

/** The doubts are in the text too, because a model may read only the text. */
export function describe(arrears: Arrears): string {
  const lines = [
    `Unit ${arrears.unit_id}, ${arrears.building}: ${balanceText(arrears.balance)}`,
    arrears.last_entry
      ? `Last ledger entry: ${arrears.last_entry}.`
      : "The ledger has no entries for this unit.",
  ];
  const doubts = [
    ...arrears.left_out.map(
      (row) => `- Row ${row.row_id} is not counted: ${row.reasons}.`,
    ),
    ...arrears.possible_duplicates.map(
      (repeat) =>
        `- The same ${repeat.entry_type} may be entered more than once ` +
        `(${repeat.row_ids.join(", ")}). RM ${repeat.extra} of it may be a copy.`,
    ),
  ];
  if (doubts.length > 0) lines.push("The balance may be wrong:", ...doubts);
  const unplaced = arrears.left_out_rows_of_unknown_units;
  if (unplaced > 0) {
    lines.push(
      `Rows in this building's ledger that name no real unit: ${String(unplaced)}. ` +
        "Any of them could belong here.",
    );
  }
  return lines.join("\n");
}

function balanceText(balance: string): string {
  if (Number(balance) === 0) return "nothing owed.";
  return balance.startsWith("-")
    ? `RM ${balance.slice(1)} paid in advance.`
    : `RM ${balance} owed.`;
}
