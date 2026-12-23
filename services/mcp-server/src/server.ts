import { connect } from "node:net";
import { parseArgs } from "node:util";

import { createApp } from "./app.ts";
import { log } from "./log.ts";
import { readSettings } from "./settings.ts";

const HOST = "127.0.0.1";

/** Asks by connecting. On Windows, starting can succeed even when another program has
 * the port, and that program could then answer instead. */
async function portInUse(port: number): Promise<boolean> {
  return new Promise((resolve) => {
    const probe = connect({ host: HOST, port, timeout: 1_000 });
    const answer = (inUse: boolean) => {
      probe.destroy();
      resolve(inUse);
    };
    probe.on("connect", () => {
      answer(true);
    });
    probe.on("error", () => {
      answer(false);
    });
    probe.on("timeout", () => {
      answer(false);
    });
  });
}

async function main(): Promise<void> {
  const { values } = parseArgs({
    options: { port: { type: "string", default: "8030" } },
  });
  const port = Number(values.port);
  const app = createApp(readSettings());
  if (await portInUse(port)) {
    throw new Error(
      `Port ${values.port} is already used by another program. Add --port with another number.`,
    );
  }
  app.listen(port, HOST, () => {
    log("started", { address: `http://${HOST}:${values.port}/mcp` });
  });
}

main().catch((error: unknown) => {
  console.error(error instanceof Error ? error.message : "Could not start");
  process.exitCode = 1;
});
