import { randomBytes } from "node:crypto";
import { createServer, type RequestListener, type Server } from "node:http";
import type { AddressInfo } from "node:net";

import { SignJWT } from "jose";

import type { Office } from "../src/office.ts";

// New for each test run, so no key is ever written in the code.
export const newSecret = () => randomBytes(36).toString("base64url");
export const SECRET = newSecret();

export const seconds = () => Math.floor(Date.now() / 1000);

export function claims(
  change: Record<string, unknown> = {},
): Record<string, unknown> {
  const now = seconds();
  return {
    sub: "R0495",
    role: "resident",
    units: ["CEM/B-03-04"],
    aud: "strata-mcp",
    iat: now,
    exp: now + 60,
    ...change,
  };
}

export async function sign(
  content: Record<string, unknown>,
  secret = SECRET,
  algorithm = "HS256",
): Promise<string> {
  return new SignJWT(content)
    .setProtectedHeader({ alg: algorithm })
    .sign(new TextEncoder().encode(secret));
}

export function arrears(
  change: Record<string, unknown> = {},
): Record<string, unknown> {
  return {
    building: "CEM",
    unit_id: "B-03-04",
    balance: "320.00",
    last_entry: "2026-11-07",
    left_out: [],
    left_out_rows_of_unknown_units: 0,
    possible_duplicates: [],
    ...change,
  };
}

export function ticket(change: Record<string, unknown> = {}) {
  return {
    ticket_id: "2",
    source: "agent",
    category: "lift",
    priority: "medium",
    status: "open",
    summary: "The lift is stuck.",
    opened_on: "2026-12-22",
    closed_on: null,
    ...change,
  };
}

export async function listen(server: Server): Promise<string> {
  await new Promise<void>((done) => server.listen(0, "127.0.0.1", done));
  const { port } = server.address() as AddressInfo;
  return `http://127.0.0.1:${String(port)}`;
}

/** Stands in for the property API, and keeps every request it got. */
export async function fakeOffice(answer: RequestListener) {
  const seen: { url: string; key: unknown }[] = [];
  const server = createServer((request, response) => {
    seen.push({
      url: request.url ?? "",
      key: request.headers["x-api-key"],
    });
    answer(request, response);
  });
  return { server, seen, url: await listen(server) };
}

export function json(body: unknown, status = 200): RequestListener {
  return (_request, response) => {
    response.writeHead(status, { "Content-Type": "application/json" });
    response.end(JSON.stringify(body));
  };
}

/** Office records for a test that needs no server. Anything not given fails. */
export function records(known: Partial<Office>): Office {
  const missing = () => Promise.reject(new Error("not expected to be asked"));
  return { arrears: missing, tickets: missing, ...known };
}
