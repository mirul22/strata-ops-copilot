import type { CallToolResult, McpServer } from "@modelcontextprotocol/server";
import { z } from "zod";

import { log } from "./log.ts";
import { Unit, type Office } from "./office.ts";
import { mayUse, officeUnavailable, unitRefused } from "./refusals.ts";
import { Caller } from "./token.ts";

const DESCRIPTION =
  "Drafts a maintenance ticket for one unit. Nothing is saved or sent. " +
  "Only the manager can approve a ticket, outside these tools.";

export const TicketDraft = z.strictObject({
  ...Unit.shape,
  category: z.enum([
    "lift",
    "plumbing",
    "electrical",
    "cleaning",
    "pest",
    "landscaping",
    "noise",
    "parking",
  ]),
  priority: z
    .enum(["high", "medium", "low"])
    .describe("High for danger, people stuck, flooding or no power"),
  summary: z
    .string()
    .trim()
    .min(1)
    .max(300)
    .describe("The fault in one sentence, without names"),
});
export type TicketDraft = z.infer<typeof TicketDraft>;

export function addTicketTool(server: McpServer, office: Office): void {
  server.registerTool(
    "create_or_triage_ticket",
    {
      description: DESCRIPTION,
      inputSchema: TicketDraft,
      outputSchema: TicketDraft,
      annotations: { readOnlyHint: true },
    },
    async (draft, context) => {
      const caller = Caller.parse(context.http?.authInfo?.extra);
      return draftTicket(caller, draft, office);
    },
  );
}

export async function draftTicket(
  caller: Caller,
  draft: TicketDraft,
  office: Office,
): Promise<CallToolResult> {
  const { building, unit_id } = draft;
  const unit = { building, unit_id };
  if (!mayUse(caller, unit)) {
    log("ticket", { user: caller.sub, result: "denied" });
    return unitRefused(caller);
  }
  // Only to learn that the unit exists. What it owes is not used.
  const reply = await office(unit);
  if (reply.kind === "unavailable") {
    log("ticket", { user: caller.sub, result: "unavailable", why: reply.why });
    return officeUnavailable();
  }
  if (reply.kind === "no_such_unit") {
    log("ticket", { user: caller.sub, result: "no_such_unit" });
    return unitRefused(caller);
  }
  log("ticket", { user: caller.sub, result: "drafted" });
  const text =
    `Draft only, nothing is saved: ${draft.priority} ${draft.category} ticket for ` +
    `unit ${unit_id}, ${building}: ${draft.summary}`;
  return { content: [{ type: "text", text }], structuredContent: draft };
}
