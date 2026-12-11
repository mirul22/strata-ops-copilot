# Architecture

> Portfolio simulation. Contoh Hartanah Sdn Bhd, its buildings, people and
> data are fictional. Nothing here is legal advice.

**Design intent.** This describes the planned design before the code
exists. Update it to match the code as each service lands, and remove this
note once it does.

## Containers

Everything runs from `docker-compose.yml` with six containers. The
synthetic office files are a batch input to ingest, not a container.

| Container | Language | What it does |
|---|---|---|
| `web` | TypeScript, Next.js | Demo UI with three screens: Ask (a question and a cited answer), Approvals (pending actions for the manager to approve or reject), Ops (latency, cost and pending-action counts). Calls only `api`. |
| `api` | Python 3.12, FastAPI | The only entry point for the UI and the CLI. Checks the JWT and role, redacts PII, runs retrieval and the agent loop (an MCP client), applies the guardrails (step cap, cost budget, tool allowlist per role), runs the approval gate, and writes the audit log and `llm_calls`. Also hosts ingest and eval as CLI commands. |
| `mcp` | TypeScript | MCP server with the five tools: `get_unit_arrears`, `create_or_triage_ticket`, `draft_notice`, `assign_contractor`, `schedule_booking`. Every input and output has a zod schema. Checks the caller's role again before running a tool. |
| `pms` | To be decided | Mock property-management API for units, arrears, tickets, bookings and contractors, seeded from `data/generate/`. Stands in for the office's Excel and spreadsheets. |
| `db` | Postgres with pgvector | One database: document chunks and their embeddings, structured data loaded by ingest, pending actions, the audit log, and `llm_calls`. |
| `jaeger` | Jaeger | Receives OpenTelemetry traces from `api` and `mcp` and shows the latency of each step in a request. |

Document embeddings run locally with fastembed (`BAAI/bge-small-en-v1.5`), so
indexing needs no API key.

External: an LLM provider (Gemini or OpenAI) for answers, or
the mock provider (`LLM_PROVIDER=mock`), which returns fixed output so the
stack and tests run without an API key.

## Diagram

```mermaid
flowchart TB
    user([Office staff: manager or admin]) --> web[web: Next.js demo UI]
    files[(Synthetic office files)] --> ingest[ingest: parse, validate, quarantine]
    ingest --> db[(db: Postgres with pgvector)]

    web --> api[api: FastAPI, auth, redaction, agent loop, approval gate]
    api -->|retrieve chunks| db
    api -->|tool calls over MCP| mcp[mcp: TypeScript MCP server]
    mcp -->|read and approved writes| pms[pms: mock property API]
    pms -.->|seeded data| db
    api -->|pending actions, audit log, llm_calls| db
    api -->|redacted prompts| llm[LLM provider or mock]

    api -.-> jaeger[jaeger: traces]
    mcp -.-> jaeger
```

`ingest` is drawn inside the flow but runs as a command in `api`, not as a
separate container.

## Request flow: one RAG question

Example: an admin asks "Can I renovate on Sunday at Residensi Meranti?"

1. `web` sends the question to `api` with the user's JWT.
2. `api` verifies the token and reads the role.
3. `api` redacts IC numbers and phone numbers from the question, if any.
4. `api` embeds the question and retrieves the top-k chunks from `db`,
   keeping each chunk's document, section and date.
5. If retrieval returns nothing above the relevance threshold, `api`
   returns "I could not find this in the documents" and does not call the
   LLM for an answer.
6. Otherwise `api` sends the question and the chunks to the LLM, with an
   instruction to answer only from the chunks and to cite each claim.
7. `api` checks that every citation points to a chunk that was retrieved.
   If two cited documents disagree, the answer shows both and says which is
   newer.
8. `api` records the call in `llm_calls` (latency, tokens, cost) and returns
   the answer with citations to `web`.

## Request flow: one agent write through approval

Example: the manager asks "Draft an arrears reminder for unit A-12-3 at
Residensi Cempaka."

1. `web` sends the request to `api` with the manager's JWT.
2. `api` verifies the token and redacts PII from the request.
3. The agent loop in `api` calls `get_unit_arrears` on `mcp`. `mcp` checks
   the role and reads the balance from `pms`.
4. The agent calls `draft_notice` on `mcp`. `mcp` returns a draft notice
   with the amount owed and citations to the relevant house rules or
   minutes. It does not save anything as sent.
5. `api` saves the draft as a **pending action** in `db` and writes an
   audit log entry: who asked, which tool, and what the draft contains.
6. The agent stops here. The loop also stops if it hits the step cap or the
   cost budget.
7. The manager opens the Approvals screen, reads the draft with its
   sources, edits it if needed, and approves or rejects.
8. On approval, `api` re-checks that the approver has the manager role,
   applies the change through `pms`, and writes a second audit entry: who
   approved, when, and what changed. On rejection, nothing is applied and
   the rejection is logged.

A resident token that asks for a draft notice is refused at step 3 or 4 by
the tool allowlist in `api` and again by `mcp`.

## Key decisions

| Decision | Reason | Alternative considered |
|---|---|---|
| Python for ingest, RAG, eval, API and agent loop; TypeScript for the MCP server and web | Python is where the RAG and eval libraries are, and the project is also practice in Python. TypeScript is already a strength for the MCP server and UI. The MCP protocol is the boundary, so the two sides do not share code. | All TypeScript: faster to write, but weaker library support for eval work and no Python practice. All Python: one language to maintain, but the MCP server would not use the TypeScript SDK that the web side already knows. |
| pgvector in the main Postgres, not a separate vector database | One database to run in Compose, back up and explain. Document chunks and structured data can be joined, for example to link a chunk to a building. The document set is small: about 12 PDFs and 4 sets of minutes. | A dedicated vector database (for example Qdrant): more features for large collections, but a second store to run and keep in sync for no gain at this size. |
| MCP for tools | Tool contracts are typed and discoverable, and the same server can be used by other MCP clients. The contract is versioned in one place, the zod schemas. | Plain REST calls from the agent to `pms`: fewer moving parts, but the tool contract would live only in the agent code. |
| Drafts plus an approval gate for every write | The manager said: "If anything goes out under our name, I want to see it first." Keeping the model away from applying changes also limits what a prompt injection can do. | Let the agent apply low-risk writes directly, such as opening a ticket: faster for staff, but it breaks the manager's condition and is harder to audit. |
| Mock LLM mode as the default | A clean clone and CI run with no API key and no cost. Tests give the same result every time. | Always call a real provider: more realistic, but tests become slow, flaky and paid, and reviewers cannot run the repo. |
| OpenTelemetry traces to Jaeger, plus an `llm_calls` table | Traces show where time goes across `api`, `mcp` and `pms`. The table answers "what does a request cost" with a simple SQL query. OpenTelemetry is vendor-neutral. | Langfuse for LLM cost and traces: richer LLM views, but another service and dependency. It is on the stretch list. |

## Open points

- Language of `pms`. The roadmap does not fix it. A small FastAPI service
  keeps the stack to two languages.
- Embeddings provider and model.
- Relevance threshold for refusing a question in step 5 of the RAG flow.
- Whether `mcp` reads `db` directly or only through `pms`. The plan is
  only through `pms`, so there is one place that owns property data.
