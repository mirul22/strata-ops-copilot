import type { CallToolResult } from "@modelcontextprotocol/server";

import type { Unit } from "./office.ts";
import type { Caller } from "./token.ts";

export function mayUse(caller: Caller, unit: Unit): boolean {
  return (
    caller.role === "manager" ||
    caller.units.includes(`${unit.building}/${unit.unit_id}`)
  );
}

/** A resident gets one answer for a neighbour's unit and for one that does not exist. */
export function unitRefused(caller: Caller): CallToolResult {
  return caller.role === "manager"
    ? failure("no_such_unit", "There is no such unit.")
    : failure("not_your_unit", "This is not one of your units.");
}

export function officeUnavailable(): CallToolResult {
  return failure(
    "office_unavailable",
    "The office records cannot be read now.",
  );
}

/** The text is for people and models. The code is for the program that called. */
export function failure(error: string, text: string): CallToolResult {
  return {
    content: [{ type: "text", text }],
    structuredContent: { error },
    isError: true,
  };
}
