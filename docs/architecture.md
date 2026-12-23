# Architecture

> Portfolio simulation. Contoh Hartanah Sdn Bhd, its buildings, people and
> data are fictional. Nothing here is legal advice.

This document has two parts: what is built, and what is planned. The order of
work is in [plan.md](plan.md).

## Built today

Python commands and one Postgres container. Three small
services run on the same computer: the API, the property API and the MCP server. The MCP server
asks the property API. The API
asks the MCP server when a person opens or changes a ticket without a message. There is no login page or UI yet.

| Part | Command | What it does |
|---|---|---|
| `data/generate/` | `python -m data.generate` | Writes the synthetic office files, with planted problems |
| `ingest/` | `python -m ingest` | Cleans the files, quarantines bad rows, removes IC and phone numbers from messages, writes a data-quality report. Output is files, not database tables |
| `rag/` | `python -m rag.index`, `python -m rag.ask` | Indexes the rule PDFs and answers questions with citations |
| `services/api/` | `python -m services.api serve` | For a caller with a signed token: answers a rule question, drafts a ticket, and lets a manager approve or reject drafts and see which messages have none |
| `services/pms/` | `python -m services.pms serve` | Stands in for the office's property system. For a caller with the service key: what a unit owes, with every reason to doubt it, and the unit's tickets. It only reads |
| `services/mcp-server/` | `npm --prefix services/mcp-server start` | Offers the tools `get_unit_arrears` and `create_or_triage_ticket` to AI programs, after checking who is asking |
| `eval/` | `python -m eval.run` | Scores 43 English or 15 Malay questions and saves each run. `eval.run_agent` does the same for 49 resident messages through the agent |
| `agent/` | `python -m agent` | Drafts a ticket from a resident message, saves it, lets a manager approve or reject it, creates the ticket once, and keeps the audit log |
| `db` | `docker compose up -d` | Postgres with pgvector. Holds `doc_chunks`, the five `agent/` tables, and LangGraph's checkpoint tables |

Document embeddings run locally with fastembed (`BAAI/bge-small-en-v1.5`), so
indexing needs no API key. Answers come from OpenAI, or from the mock provider
(`LLM_PROVIDER=mock`, the default), which needs no key.

```mermaid
flowchart LR
    files[(Synthetic office files)] --> ingest[ingest] --> out[(Clean files and quarantine)]
    files --> index[rag.index] --> db[(Postgres with pgvector)]
    staff([Office staff]) --> ask[rag.ask] --> db
    ask -->|redacted prompt| llm[OpenAI or mock]
```

### Questions in Malay

The embedding model and the rule documents are in English. When a model writes the
answer, `rag/translate.py` first asks it for the question in plain English. The
search and the conflict check use that English question. The model that answers
gets the question as it was asked. `rag/language.py` decides between English and
Malay by counting common words, and picks the prompt and the refusal sentence. Rules
are quoted in English.

Plain English questions skip the translation. One common Malay word or a Chinese
character is enough to send the question, because a needless translation costs about
1.4 s, and a missed one can cost the answer. Extracts do not use a model, so they
are searched with the question as it was asked.

Three fixes were planned. A multilingual embedding model was tried and rejected,
and HyDE (searching with an answer drafted by the model) was skipped because
translation already passed. See [eval-report.md](eval-report.md).

## Approval agent (slice B)

One Python process on the command line, using the same Postgres. It reads one
cleaned resident message and drafts a maintenance ticket. The manager approves
or rejects it, and the ticket is created once.

```mermaid
flowchart TB
    msg[(Cleaned message)] --> draft[draft: model fills a typed form]
    draft -->|no ticket, or refused| log[(audit_log)]
    draft -->|ticket| save[save pending action]
    save --> wait[wait for the manager]
    manager([Manager]) -->|approve or reject| actions[(pending_actions)]
    wait -->|reads status| actions
    wait -->|approved| apply[apply: one transaction]
    apply --> tickets[(tickets)]
    apply --> actions
    apply --> log
    actions -.->|every change| log
```

- LangGraph runs the steps and saves its place in Postgres, so a stopped run
  can continue. That checkpoint never decides whether something is approved.
  The `pending_actions` table does.
- Any step can run twice after a crash, so each one is safe to repeat.
- The process exits while it waits. `approve` records the decision and then
  continues the saved run.
- The model returns a draft and has no tools. Building, unit and resident come
  from the message record.
- Only `agent/tools.py` writes a ticket. It stays in the API's process, because the ticket,
  the action and the audit row are saved in one transaction.

## Planned later: the full system (slice D)

Everything from here down to "Key decisions" is planned. The steps of the RAG
flow that exist today are marked.

Everything will run from `docker-compose.yml` with six containers. The
synthetic office files are a batch input to ingest, not a container.

| Container | Language | What it does |
|---|---|---|
| `web` | TypeScript, Next.js | Demo UI with three screens: Ask (a question and a cited answer), Approvals (pending actions for the manager to approve or reject), Ops (latency, cost and pending-action counts). Calls only `api`. |
| `api` | Python 3.12, FastAPI | The only entry point for the UI and the CLI. Checks the JWT and role, redacts PII, runs retrieval and the agent loop (an MCP client), applies the guardrails (step cap, cost budget, tool allowlist per role), runs the approval gate, and writes the audit log and `llm_calls`. Also hosts ingest and eval as CLI commands. |
| `mcp` | TypeScript | MCP server with the five tools: `get_unit_arrears`, `create_or_triage_ticket`, `draft_notice`, `assign_contractor`, `schedule_booking`. Every input and output has a zod schema. Checks the caller's role again before running a tool. The first two work today. |
| `pms` | Python 3.12, FastAPI | Mock property-management API. Arrears and tickets work today, from the files `ingest` writes. Bookings and contractors come with their tools. Stands in for the office's Excel and spreadsheets. |
| `db` | Postgres with pgvector | One database: document chunks and their embeddings, structured data loaded by ingest, pending actions, the audit log, and `llm_calls`. |
| `jaeger` | Jaeger | Receives OpenTelemetry traces from `api` and `mcp` and shows the latency of each step in a request. |

External: OpenAI for answers and drafts, or the mock provider, which returns
fixed output so the stack and tests run without an API key.

### Diagram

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

### Request flow: one RAG question

Steps 3 to 7 work today in `rag.ask`, without `web` or `api`. Steps 1, 2 and 8
are planned.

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

### Request flow: one agent write through approval

Example: the manager asks "Draft an arrears reminder for unit A-12-3 at
Residensi Cempaka."

1. `web` sends the request to `api` with the manager's JWT.
2. `api` verifies the token and redacts PII from the request.
3. The agent loop in `api` calls `get_unit_arrears` on `mcp`, with a new token
   made for `mcp` only. `mcp` checks the token and role and reads the balance from `pms`.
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
| The approval agent starts as a command line in one process | The hard parts are approving once, surviving a crash and keeping an honest log. They can be tested without an API, login or UI around them. | Build the API and MCP server first: closer to the final shape, but the risky part comes last. |
| LangGraph with its Postgres checkpointer | A run can stop for hours while the manager decides, and continue after a restart. It uses the database already there. | A status column and a plain script: fewer dependencies, and enough for this one flow, but more hand-written code as later flows get longer. |
| The approval table is the authority, not the checkpoint | Approval is a business record that must be queried, locked and audited. A checkpoint is the library's private format. | Trust the value passed when the graph resumes: less code, but anything able to resume a run could approve it. |
| Python for ingest, RAG, eval, API and agent loop; TypeScript for the MCP server and web | Python is where the RAG and eval libraries are, and the project is also practice in Python. TypeScript is already a strength for the MCP server and UI. The MCP protocol is the boundary, so the two sides do not share code. | All TypeScript: faster to write, but weaker library support for eval work and no Python practice. All Python: one language to maintain, but the MCP server would not use the TypeScript SDK that the web side already knows. |
| pgvector in the main Postgres, not a separate vector database | One database to run in Compose, back up and explain. Document chunks and structured data can be joined, for example to link a chunk to a building. The document set is small: about 12 PDFs and 4 sets of minutes. | A dedicated vector database (for example Qdrant): more features for large collections, but a second store to run and keep in sync for no gain at this size. |
| MCP for tools | Tool contracts are typed and discoverable, and the same server can be used by other MCP clients. The contract is versioned in one place, the zod schemas. | Plain REST calls from the agent to `pms`: fewer moving parts, but the tool contract would live only in the agent code. |
| Drafts plus an approval gate for every write | The manager said: "If anything goes out under our name, I want to see it first." Keeping the model away from applying changes also limits what a prompt injection can do. | Let the agent apply low-risk writes directly, such as opening a ticket: faster for staff, but it breaks the manager's condition and is harder to audit. |
| Mock LLM mode as the default | A clean clone and CI run with no API key and no cost. Tests give the same result every time. | Always call a real provider: more realistic, but tests become slow, flaky and paid, and reviewers cannot run the repo. |
| OpenTelemetry traces to Jaeger, plus an `llm_calls` table | Traces show where time goes across `api`, `mcp` and `pms`. The table answers "what does a request cost" with a simple SQL query. OpenTelemetry is vendor-neutral. | Langfuse for LLM cost and traces: richer LLM views, but another service and dependency. It is on the stretch list. |

### Property API

It reads the cleaned files once at the start, about 13,000 ledger rows in a tenth of a
second, and takes approved tickets from Postgres. A balance is charges minus payments. Next
to it come the ledger rows that ingest left out for that unit, the entries that may be
duplicates and how much they come to, and how many rows in that building name no real
unit. Nothing is corrected by guessing.

Callers send a service key. It proves which program is asking, not which person. The MCP
server will check the person's token and role before it asks.

### MCP server

It holds no data and cannot write. For each call it checks the token, checks that the caller
may see the unit, asks the property API with its own key, and checks the shape of the reply.
A field it does not know stops the reply. The doubts about a balance are in the text of the
answer as well as in the data, because a model may read only the text.

Opening a ticket goes through two checks. `POST /tickets` in the API asks the MCP server,
with a new token for the user who is calling. The server checks the unit and gives back a
draft. The API compares it with what was asked, saves it as a pending action, and writes the
audit log. The manager then approves it like any other draft.

Changing a ticket works the same way, for a manager only. The draft holds the old and the new
category, priority and status. On approval the ticket is locked and compared with the old
values. If it is no longer the same, nothing changes and the draft keeps waiting.

## Open points

Decided since the first version: embeddings run locally with
`bge-small-en-v1.5`, and the relevance threshold is 0.60 (`rag/answer.py`).

- Whether `mcp` reads `db` directly or only through `pms`. The plan is
  only through `pms`, so there is one place that owns property data.
