/** Calls one tool with the token in MCP_TOKEN:
 * node scripts/call.ts get_unit_arrears building=CEM unit_id=B-03-04 */
import { parseArgs } from "node:util";

import {
  Client,
  StreamableHTTPClientTransport,
} from "@modelcontextprotocol/client";

async function main(): Promise<void> {
  const { values, positionals } = parseArgs({
    allowPositionals: true,
    options: { url: { type: "string", default: "http://127.0.0.1:8030/mcp" } },
  });
  const [name, ...fields] = positionals;
  const token = process.env["MCP_TOKEN"];
  if (!name || !token) {
    throw new Error("Set MCP_TOKEN, then name a tool and its fields.");
  }
  const client = new Client({ name: "try-a-tool", version: "0.1.0" });
  await client.connect(
    new StreamableHTTPClientTransport(new URL(values.url), {
      requestInit: { headers: { Authorization: `Bearer ${token}` } },
    }),
  );
  const result = await client.callTool({
    name,
    arguments: Object.fromEntries(fields.map((field) => pair(field))),
  });
  for (const block of result.content) {
    if (block.type === "text") console.log(block.text);
  }
  if (result.isError) process.exitCode = 1;
  await client.close();
}

function pair(field: string): [string, string] {
  const at = field.indexOf("=");
  if (at < 1) throw new Error(`Write ${field} as name=value.`);
  return [field.slice(0, at), field.slice(at + 1)];
}

main().catch((error: unknown) => {
  console.error(error instanceof Error ? error.message : "The call failed");
  process.exitCode = 1;
});
