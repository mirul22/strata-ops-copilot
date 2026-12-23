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

export type OfficeReply =
  | { kind: "found"; arrears: Arrears }
  | { kind: "no_such_unit" }
  | { kind: "unavailable"; why: string };

export type Office = (unit: Unit) => Promise<OfficeReply>;

export function propertyApi(url: string, key: string): Office {
  return async ({ building, unit_id }) => {
    try {
      const reply = await fetch(`${url}/units/${building}/${unit_id}/arrears`, {
        headers: { "X-API-Key": key },
        // Following a redirect would send the key to another address.
        redirect: "error",
        signal: AbortSignal.timeout(TIMEOUT_MS),
      });
      if (reply.status === 404) return { kind: "no_such_unit" };
      if (!reply.ok) return unavailable(`status ${String(reply.status)}`);
      const arrears = Arrears.parse(await reply.json());
      if (arrears.building !== building || arrears.unit_id !== unit_id) {
        return unavailable("another unit in the reply");
      }
      return { kind: "found", arrears };
    } catch (error) {
      return unavailable(error instanceof Error ? error.name : "unknown");
    }
  };
}

function unavailable(why: string): OfficeReply {
  return { kind: "unavailable", why };
}
