import { createServer, type Server } from "node:http";

import {
  localhostHostValidation,
  localhostOriginValidation,
  toNodeHandler,
} from "@modelcontextprotocol/node";
import {
  createMcpHandler,
  McpServer,
  requireBearerAuth,
} from "@modelcontextprotocol/server";

import { addArrearsTool } from "./arrears.ts";
import { log } from "./log.ts";
import { propertyApi } from "./office.ts";
import type { Settings } from "./settings.ts";
import { addTicketTool } from "./ticket.ts";
import { tokenVerifier } from "./token.ts";

export function createApp(settings: Settings): Server {
  const office = propertyApi(settings.officeUrl, settings.officeKey);
  const tools = createMcpHandler(() => {
    const server = new McpServer({ name: "strata-office", version: "0.1.0" });
    addArrearsTool(server, office);
    addTicketTool(server, office);
    return server;
  });
  const signedIn = requireBearerAuth({
    verifier: tokenVerifier(settings.tokenSecret),
  });
  const handle = toNodeHandler({
    async fetch(request) {
      const auth = await signedIn(request);
      if (auth instanceof Response) return auth;
      return tools.fetch(request, { authInfo: auth });
    },
  });
  // A web page open in a browser on this computer could otherwise reach the server.
  const hostAllowed = localhostHostValidation();
  const originAllowed = localhostOriginValidation();
  return createServer((request, response) => {
    if (!hostAllowed(request, response) || !originAllowed(request, response)) {
      return;
    }
    if (request.url !== "/mcp") {
      response.writeHead(404).end();
      return;
    }
    handle(request, response).catch(() => {
      log("request_failed");
      response.destroy();
    });
  });
}
