import {
  OAuthError,
  OAuthErrorCode,
  type OAuthTokenVerifier,
} from "@modelcontextprotocol/server";
import { errors, jwtVerify } from "jose";
import { z } from "zod";

import { log } from "./log.ts";

const AUDIENCE = "strata-mcp";
const LIFETIME_SECONDS = 5 * 60;

export const Caller = z.object({
  sub: z.string().min(1),
  role: z.enum(["manager", "resident"]),
  // Such as "CEM/B-03-04". Empty for a manager, who may ask about any unit.
  units: z.array(z.string()),
});
export type Caller = z.infer<typeof Caller>;

const Claims = Caller.extend({
  // One audience only. The library would also accept a list that holds this one.
  aud: z.literal(AUDIENCE),
  exp: z.number(),
});

export function tokenVerifier(secret: string): OAuthTokenVerifier {
  const key = new TextEncoder().encode(secret);
  return {
    async verifyAccessToken(token) {
      try {
        const { payload } = await jwtVerify(token, key, {
          // Fixed here, because the token's own header could name "none".
          algorithms: ["HS256"],
          audience: AUDIENCE,
          requiredClaims: ["iat", "exp"],
          maxTokenAge: LIFETIME_SECONDS,
        });
        const { exp, aud, ...caller } = Claims.parse(payload);
        return {
          token,
          clientId: aud,
          scopes: [],
          expiresAt: exp,
          extra: caller,
        };
      } catch (error) {
        log("token_refused", { why: reason(error) });
        throw new OAuthError(OAuthErrorCode.InvalidToken, "Not signed in");
      }
    },
  };
}

/** Only the kind of problem, because the full message can quote the token. */
function reason(error: unknown): string {
  if (error instanceof errors.JOSEError) return error.code;
  return error instanceof z.ZodError ? "wrong_claims" : "unknown";
}
