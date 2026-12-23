import assert from "node:assert/strict";
import { mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, beforeEach, test } from "node:test";
import { pathToFileURL } from "node:url";

import { readSettings } from "../src/settings.ts";
import { newSecret } from "./support.ts";

const NAMES = ["MCP_TOKEN_SECRET", "PMS_API_KEY", "PMS_URL"];
const before = { ...process.env };

beforeEach(() => {
  for (const name of NAMES) Reflect.deleteProperty(process.env, name);
});
afterEach(() => {
  Object.assign(process.env, before);
});

function envFile(values: Record<string, string>): URL {
  const path = join(mkdtempSync(join(tmpdir(), "mcp-")), ".env");
  const lines = Object.entries(values).map(
    ([name, value]) => `${name}=${value}`,
  );
  writeFileSync(path, lines.join("\n"));
  return pathToFileURL(path);
}

test("only this server's own settings are taken from .env", () => {
  const own = { MCP_TOKEN_SECRET: newSecret(), PMS_API_KEY: newSecret() };
  const others = { API_TOKEN_SECRET: newSecret(), OPENAI_API_KEY: newSecret() };
  const settings = readSettings(envFile({ ...own, ...others }));
  assert.deepEqual(settings, {
    tokenSecret: own.MCP_TOKEN_SECRET,
    officeKey: own.PMS_API_KEY,
    officeUrl: "http://127.0.0.1:8020",
  });
  for (const name of Object.keys(others)) {
    assert.equal(process.env[name], before[name]);
  }
});

for (const missing of ["MCP_TOKEN_SECRET", "PMS_API_KEY"]) {
  for (const value of ["", "short"]) {
    test(`the server does not start with ${missing}=${value}`, () => {
      const good = { MCP_TOKEN_SECRET: newSecret(), PMS_API_KEY: newSecret() };
      const file = envFile({ ...good, [missing]: value });
      assert.throws(() => readSettings(file), new RegExp(`Set ${missing}`));
    });
  }
}
