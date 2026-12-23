import { existsSync, readFileSync } from "node:fs";
import { parseEnv } from "node:util";

const ENV_FILE = new URL("../../../.env", import.meta.url);
const MIN_SECRET_BYTES = 32;

export interface Settings {
  tokenSecret: string;
  officeKey: string;
  officeUrl: string;
}

/** Takes only this server's own values, so the other secrets in .env stay out of it. */
export function readSettings(file: URL = ENV_FILE): Settings {
  const saved = existsSync(file) ? parseEnv(readFileSync(file, "utf8")) : {};
  const value = (name: string) => process.env[name] ?? saved[name];
  return {
    tokenSecret: secret("MCP_TOKEN_SECRET", value("MCP_TOKEN_SECRET")),
    officeKey: secret("PMS_API_KEY", value("PMS_API_KEY")),
    officeUrl: value("PMS_URL") ?? "http://127.0.0.1:8020",
  };
}

function secret(name: string, value: string | undefined): string {
  if (!value || Buffer.byteLength(value) < MIN_SECRET_BYTES) {
    throw new Error(
      `Set ${name} in .env to at least ${String(MIN_SECRET_BYTES)} characters.`,
    );
  }
  return value;
}
