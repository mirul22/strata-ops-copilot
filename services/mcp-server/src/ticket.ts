import type { CallToolResult, McpServer } from "@modelcontextprotocol/server";
import { z } from "zod";

import { log } from "./log.ts";
import { Category, Priority, Status, Unit, type Office } from "./office.ts";
import { failure, mayUse, officeUnavailable, unitRefused } from "./refusals.ts";
import { Caller } from "./token.ts";

const DESCRIPTION =
  "Drafts a new maintenance ticket for one unit, or a change to one that exists. " +
  "Nothing is saved or sent. Only the manager can approve a draft, outside these " +
  "tools. To create, give category, priority and summary. To triage, give the " +
  "ticket_id and the new category, priority or status.";

const TicketId = z.string().regex(/^[1-9]\d{0,8}$/);
const Summary = z.string().trim().min(1).max(300);

const Create = z.strictObject({
  action: z.literal("create"),
  ...Unit.shape,
  category: Category,
  priority: Priority,
  summary: Summary,
});

const Triage = z.strictObject({
  action: z.literal("triage"),
  ...Unit.shape,
  ticket_id: TicketId,
  category: Category.optional(),
  priority: Priority.optional(),
  status: Status.optional(),
});

export const Request = z.discriminatedUnion("action", [Create, Triage]);

// The fields of both, because many clients accept only a plain object here. The tool
// then checks the request against Create or Triage.
const Input = z.strictObject({
  action: z.enum(["create", "triage"]),
  ...Unit.shape,
  ticket_id: TicketId.optional().describe("For triage only"),
  category: Category.optional(),
  priority: Priority.optional().describe(
    "High for danger, people stuck, flooding or no power",
  ),
  status: Status.optional().describe("For triage only"),
  summary: Summary.optional().describe(
    "For create only. The fault in one sentence, without names",
  ),
});

const State = z.strictObject({
  category: Category,
  priority: Priority,
  status: Status,
});

const Output = z.strictObject({
  action: z.enum(["create", "triage"]),
  ...Unit.shape,
  category: Category.optional(),
  priority: Priority.optional(),
  summary: Summary.optional(),
  ticket_id: TicketId.optional(),
  before: State.optional(),
  after: State.optional(),
});

export function addTicketTool(server: McpServer, office: Office): void {
  server.registerTool(
    "create_or_triage_ticket",
    {
      description: DESCRIPTION,
      inputSchema: Input,
      outputSchema: Output,
      annotations: { readOnlyHint: true },
    },
    async (input, context) => {
      const caller = Caller.parse(context.http?.authInfo?.extra);
      const request = Request.safeParse(input);
      if (!request.success) {
        return refuse(caller, "wrong_fields", "Wrong fields for this action.");
      }
      return request.data.action === "create"
        ? draftTicket(caller, request.data, office)
        : draftChange(caller, request.data, office);
    },
  );
}

export async function draftTicket(
  caller: Caller,
  request: z.infer<typeof Create>,
  office: Office,
): Promise<CallToolResult> {
  const { building, unit_id, priority, category, summary } = request;
  const unit = { building, unit_id };
  if (!mayUse(caller, unit)) {
    logResult(caller, "denied");
    return unitRefused(caller);
  }
  // Only to learn that the unit exists. What it owes is not used.
  const reply = await office.arrears(unit);
  if (reply.kind !== "found") return notRead(caller, reply);
  logResult(caller, "drafted");
  return drafted(
    `${priority} ${category} ticket for unit ${unit_id}, ${building}: ${summary}`,
    request,
  );
}

export async function draftChange(
  caller: Caller,
  request: z.infer<typeof Triage>,
  office: Office,
): Promise<CallToolResult> {
  const { action, building, unit_id, ticket_id, ...changes } = request;
  if (caller.role !== "manager") {
    return refuse(
      caller,
      "manager_only",
      "Only a manager can change a ticket.",
    );
  }
  const reply = await office.tickets({ building, unit_id });
  if (reply.kind !== "found") return notRead(caller, reply);
  // The office's own old tickets are in a file that nobody can change here.
  const ticket = reply.value.find(
    (found) => found.source === "agent" && found.ticket_id === ticket_id,
  );
  if (!ticket) {
    return refuse(caller, "no_such_ticket", "This unit has no such ticket.");
  }
  const before = State.strip().parse(ticket);
  const after = State.parse({ ...before, ...changes });
  const text = changeText(before, after);
  if (!text) {
    return refuse(caller, "no_change", "The ticket is already like that.");
  }
  logResult(caller, "drafted");
  return drafted(`change ticket ${ticket_id}: ${text}`, {
    action,
    building,
    unit_id,
    ticket_id,
    before,
    after,
  });
}

function changeText(
  before: z.infer<typeof State>,
  after: z.infer<typeof State>,
): string {
  return (["category", "priority", "status"] as const)
    .filter((field) => before[field] !== after[field])
    .map((field) => `${field} from ${before[field]} to ${after[field]}`)
    .join(", ");
}

function drafted(text: string, draft: z.infer<typeof Output>): CallToolResult {
  return {
    content: [{ type: "text", text: `Draft only, nothing is saved: ${text}` }],
    structuredContent: draft,
  };
}

function notRead(
  caller: Caller,
  reply: { kind: "no_such_unit" } | { kind: "unavailable"; why: string },
): CallToolResult {
  if (reply.kind === "no_such_unit") {
    logResult(caller, "no_such_unit");
    return unitRefused(caller);
  }
  log("ticket", { user: caller.sub, result: "unavailable", why: reply.why });
  return officeUnavailable();
}

function refuse(caller: Caller, error: string, text: string): CallToolResult {
  logResult(caller, error);
  return failure(error, text);
}

function logResult(caller: Caller, result: string): void {
  log("ticket", { user: caller.sub, result });
}
