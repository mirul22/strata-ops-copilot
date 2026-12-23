import { z } from "zod";

const TIMEOUT_MS = 5_000;

export const Unit = z.strictObject({
  building: z.enum(["MER", "CEM", "SER"]),
  unit_id: z
    .string()
    .regex(/^[A-Z]-\d{2}-\d{2}$/)
    .describe("Such as B-03-04"),
});
export type Unit = z.infer<typeof Unit>;

// Text and ids have a fixed shape, because a model reads them. A field that is not
// listed is an error, so nothing new in the office's reply can pass by accident.
const Money = z.string().regex(/^-?\d+\.\d{2}$/);
const RowId = z.string().regex(/^[A-Z]{3}-\d{5}$/);

export const Arrears = z.strictObject({
  ...Unit.shape,
  balance: Money.describe("Charges minus payments, in RM"),
  last_entry: z.iso.date().nullable(),
  left_out: z.array(
    z.strictObject({
      row_id: RowId,
      reasons: z.string().regex(/^[a-z_,; ]{1,200}$/),
    }),
  ),
  left_out_rows_of_unknown_units: z.int().nonnegative(),
  possible_duplicates: z.array(
    z.strictObject({
      entry_type: z.enum(["charge", "payment"]),
      row_ids: z.array(RowId).min(2),
      extra: Money,
    }),
  ),
});
export type Arrears = z.infer<typeof Arrears>;

export const Category = z.enum([
  "lift",
  "plumbing",
  "electrical",
  "cleaning",
  "pest",
  "landscaping",
  "noise",
  "parking",
]);
export const Priority = z.enum(["high", "medium", "low"]);
export const Status = z.enum(["open", "in_progress", "closed"]);

const Ticket = z.strictObject({
  ticket_id: z.string(),
  source: z.enum(["office", "agent"]),
  category: Category,
  priority: Priority,
  status: Status,
  summary: z.string(),
  opened_on: z.iso.date(),
  closed_on: z.iso.date().nullable(),
});
export type Ticket = z.infer<typeof Ticket>;

export type Reply<T> =
  | { kind: "found"; value: T }
  | { kind: "no_such_unit" }
  | { kind: "unavailable"; why: string };

export interface Office {
  arrears: (unit: Unit) => Promise<Reply<Arrears>>;
  tickets: (unit: Unit) => Promise<Reply<Ticket[]>>;
}

export function propertyApi(url: string, key: string): Office {
  async function read<T>(
    { building, unit_id }: Unit,
    what: string,
    shape: z.ZodType<T>,
  ): Promise<Reply<T>> {
    try {
      const reply = await fetch(`${url}/units/${building}/${unit_id}/${what}`, {
        headers: { "X-API-Key": key },
        // Following a redirect would send the key to another address.
        redirect: "error",
        signal: AbortSignal.timeout(TIMEOUT_MS),
      });
      if (reply.status === 404) return { kind: "no_such_unit" };
      if (!reply.ok) return unavailable(`status ${String(reply.status)}`);
      return { kind: "found", value: shape.parse(await reply.json()) };
    } catch (error) {
      return unavailable(error instanceof Error ? error.name : "unknown");
    }
  }
  return {
    async arrears(unit) {
      const reply = await read(unit, "arrears", Arrears);
      const other =
        reply.kind === "found" &&
        (reply.value.building !== unit.building ||
          reply.value.unit_id !== unit.unit_id);
      return other ? unavailable("another unit in the reply") : reply;
    },
    tickets: (unit) => read(unit, "tickets", z.array(Ticket)),
  };
}

function unavailable(why: string): { kind: "unavailable"; why: string } {
  return { kind: "unavailable", why };
}
