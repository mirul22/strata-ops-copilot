import assert from "node:assert/strict";
import { test } from "node:test";

import { tokenVerifier } from "../src/token.ts";
import { claims, newSecret, seconds, SECRET, sign } from "./support.ts";

const verifier = tokenVerifier(SECRET);
const refused = { message: "Not signed in" };

test("a good token gives the caller and their units", async () => {
  const auth = await verifier.verifyAccessToken(await sign(claims()));
  assert.deepEqual(auth.extra, {
    sub: "R0495",
    role: "resident",
    units: ["CEM/B-03-04"],
  });
});

const wrong: Record<string, () => Promise<string>> = {
  "another secret": () => sign(claims(), newSecret()),
  "made for the API": () => sign(claims({ aud: "strata-api" })),
  "two audiences": () => sign(claims({ aud: ["strata-mcp", "strata-api"] })),
  expired: () => sign(claims({ iat: seconds() - 100, exp: seconds() - 1 })),
  "older than 5 minutes": () =>
    sign(claims({ iat: seconds() - 301, exp: seconds() + 60 })),
  "issued in the future": () => sign(claims({ iat: seconds() + 60 })),
  "unknown role": () => sign(claims({ role: "admin" })),
  "empty user": () => sign(claims({ sub: "" })),
  "units as text": () => sign(claims({ units: "CEM/B-03-04" })),
  "not a token": () => Promise.resolve("hello"),
};

for (const [name, make] of Object.entries(wrong)) {
  test(`a token is refused: ${name}`, async () => {
    await assert.rejects(verifier.verifyAccessToken(await make()), refused);
  });
}

for (const claim of ["sub", "role", "units", "aud", "iat", "exp"]) {
  test(`a token without ${claim} is refused`, async () => {
    const token = await sign(claims({ [claim]: undefined }));
    await assert.rejects(verifier.verifyAccessToken(token), refused);
  });
}

test("an unsigned token is refused", async () => {
  const part = (value: unknown) =>
    Buffer.from(JSON.stringify(value)).toString("base64url");
  const token = `${part({ alg: "none" })}.${part(claims())}.`;
  await assert.rejects(verifier.verifyAccessToken(token), refused);
});

test("a token signed with another algorithm is refused", async () => {
  // Long enough for HS512, so only the fixed algorithm can stop it.
  const long = SECRET.repeat(2);
  const token = await sign(claims(), long, "HS512");
  await assert.rejects(tokenVerifier(long).verifyAccessToken(token), refused);
});
