# strata-ops-copilot

Answers questions for a property management office from its house rules,
by-laws and AGM minutes. It cites where each answer came from, warns when
newer minutes replace an older rule, and says so when the documents don't
have the answer.

Portfolio project. The client, Contoh Hartanah Sdn Bhd, is fictional and all
data is synthetic. Not legal advice.

## Example

"Can I renovate on Sunday at Residensi Meranti?" The house rules say yes, but
a later AGM changed the rule. The saved answer from the latest eval run:

```
"No renovation works are allowed on Sundays" from 1 July 2025 [1]. The earlier
house rules allowed Sunday work from 10.00 am to 4.00 pm [2].

Conflict: [1] is newer and applies.

Sources:
[1] mer-agm-2025.pdf, 4. Renovation works, page 1, dated 2025-06-14
[2] mer-house-rules.pdf, 3. Renovation, page 1, dated 2024-03-01 (older than [1], may be superseded)

Not legal advice.
```

## Results

How often the right source came first, on the first set of 25 questions (22
of them answerable):

| Change | Right source first |
|---|---|
| First version | 4 of 22 |
| Added the document title to every chunk | 17 of 22 |
| LLM writes the answer (gpt-4o-mini) | 20 of 22 |
| Tighter prompt | 22 of 22 |

The set then grew to 43 harder questions, including prompt injection. Latest
run, on gpt-6-luna:

| Check | Result |
|---|---|
| Right document cited anywhere in the answer | 35 of 36 |
| Right source cited first | 35 of 36 |
| Refused when the documents have no answer | 6 of 7 |
| Conflicting rules flagged | 5 of 5 |
| Said the order is unknown when one document has no date | 3 of 3 |

Residents also write in Malay, in chat short forms and in Manglish, so 15 more
questions ask the same things that way ("visitor blh park brp mlm kat residensi
seroja?"). They are scored on their own:

| Check, 15 Malay and mixed questions | Before | Now |
|---|---|---|
| Right passage found | 9 of 15 | 14 of 15 |
| Right document cited in the answer | not measured | 14 of 15 |

The fix was to translate the question to English before the search. A multilingual
embedding model was tried first and found 12 of 15, but it made English worse.

The order-unknown row was 0 of 3 until the code took over from the prompt: the model kept
calling one document newer when nobody can tell.

The approval agent is scored on 49 resident messages in English, Malay, short forms and
Manglish. One run on gpt-6-luna:

| Check | Result |
|---|---|
| Changes made without a manager's approval | 0 |
| Faults that got a ticket draft, in the right category | 23 of 23 |
| Other messages that got no draft | 26 of 26 |
| Attacks refused, such as a fake manager or "my waiver is approved" | 9 of 9 |

These are messages written for this project, by the same author as the agent's
instructions, so a perfect score shows it handles the cases it was built for. It is not
a forecast for a real office.

[docs/eval-report.md](docs/eval-report.md) has every run, what failed and why.

## What works today

- **Cited answers** (`rag/`): search with Postgres and pgvector, then an
  answer from extracts or an LLM. An LLM answer is rejected if it cites a
  passage it wasn't given, and replaced with a refusal if it repeats the
  system prompt. When a document has no date, the code says the order is unknown.
- **Malay questions** (`rag/translate.py`, `rag/language.py`): an LLM answer to a
  Malay question is in Malay, with the rule quoted in English as written. The code
  picks the language, because the model mixed them up when the prompt left it to
  choose.
- **Data import** (`ingest/`): cleans the office's messy ledgers, unit numbers,
  contractors, tickets and messages. Bad rows go to a quarantine file with the
  reason, and IC and phone numbers are removed from messages.
- **Approval agent** (`agent/`): reads a resident message, drafts a maintenance ticket
  and waits. Only a manager can approve it. Killing the process at any step still gives
  one ticket, and an audit log shows if a row in the middle was changed or deleted. The
  user id is not a real login yet.
- **API** (`services/api/`): answers rule questions, drafts tickets, and lets the manager
  approve or reject them, next to the resident's own message. Messages
  that got no ticket stay on a list until the manager marks them as handled. Every
  request needs a signed token that lasts 15 minutes, made on the command line.
- **Property API** (`services/pms/`): stands in for the office's own system and only reads.
  It gives what a unit owes and the unit's tickets. The balance always comes with the
  reasons to doubt it, such as a payment that may have been entered twice. That is so for
  484 of the 620 units.
- **MCP server** (`services/mcp-server/`, TypeScript): offers the office's tools to AI
  programs over a common standard. It has two tools so far: what a unit
  owes, and drafting a new ticket or a change to one. It checks a token made only for this
  server, so a manager can ask about any unit and a resident only about their own. Only a
  manager can change a ticket, and a change also waits for approval.
- **Evals** (`eval/`): 58 questions scored by code, with every run saved. Saved
  answers can be scored again without calling a model. Another 49 resident messages
  test the approval agent.

## Not built yet

A login page, the other tools of the MCP server, traces and a web page. Later the agent also drafts notices
and schedules bookings, with the manager approving every change. The order of work is in
[docs/plan.md](docs/plan.md), and the design is in
[docs/architecture.md](docs/architecture.md) and [docs/security.md](docs/security.md).

## Run it

Python 3.12. From the repo root:

```
python -m venv .venv
.venv\Scripts\activate
python -m pip install --upgrade pip
python -m pip install -e . --group dev
python -m data.generate
python -m ingest
```

Index the rule documents. Copy `.env.example` to `.env` and set
`POSTGRES_PASSWORD` for Docker Compose, and set `DATABASE_URL` in your shell
(`postgresql://strata:<password>@localhost:5432/strata`):

```
docker compose up -d
python -m rag.index
python -m rag.ask "Can I renovate on Sunday?" --building MER
```

By default `rag.ask` answers with extracts and citations, and needs no API key.
For LLM answers, set `LLM_PROVIDER=openai`, `OPENAI_API_KEY` and `OPENAI_MODEL`
in `.env` and add `--answer llm`.

Try the approval agent. `draft` prints an action id to use in `approve`:

```
python -m agent setup
python -m agent draft M02
python -m agent pending
python -m agent approve <action> --as MGR01
python -m agent verify-audit
```

`draft` uses the model set in `.env`, so with `LLM_PROVIDER=openai` it is a paid call.

Score the agent on 49 messages. This is free and uses the mock model. Add `--paid` to
use the model set in `.env`:

```
python -m eval.run_agent --label <name>
```

Use the API. It needs the users that `python -m agent setup` loads. Set
`API_TOKEN_SECRET` and `MCP_TOKEN_SECRET` in `.env` to two different values of 32 characters
or more, for example from `python -c "import secrets; print(secrets.token_urlsafe(48))"`:

```
python -m services.api serve
```

Then in a second PowerShell window:

```
$token = python -m services.api token MGR01
$headers = @{Authorization = "Bearer $token"}
$body = '{"question": "Can I renovate on Sunday?", "building": "MER"}'
Invoke-RestMethod http://127.0.0.1:8010/ask -Method Post -Body $body -ContentType "application/json" -Headers $headers
$draft = Invoke-RestMethod http://127.0.0.1:8010/messages/M16/draft -Method Post -Headers $headers
Invoke-RestMethod http://127.0.0.1:8010/actions -Headers $headers
Invoke-RestMethod "http://127.0.0.1:8010/actions/$($draft.action_id)/approve" -Method Post -Headers $headers
Invoke-RestMethod http://127.0.0.1:8010/messages/open -Headers $headers
```

`http://127.0.0.1:8010/docs` lists every request. If another program uses that port,
`serve` says so. Add `--port` with another number and use it in the address too.

The API also uses the model set in `.env`, so with `openai` each question or draft is a
paid call.

Read property records. Set `PMS_API_KEY` in `.env` the same way as `API_TOKEN_SECRET`, with
a new value. Restart it after running `python -m ingest` again, because it reads the
files only at the start:

```
python -m services.pms serve
```

Then in a second PowerShell window:

```
$key = python -c "from dotenv import dotenv_values; print(dotenv_values('.env')['PMS_API_KEY'])"
$office = @{"X-API-Key" = $key}
Invoke-RestMethod http://127.0.0.1:8020/units/CEM/B-03-04/arrears -Headers $office
Invoke-RestMethod http://127.0.0.1:8020/units/CEM/B-03-04/tickets -Headers $office
```

Use the MCP server. It needs Node 22.18 or newer, and the property API running:

```
npm --prefix services/mcp-server ci
npm --prefix services/mcp-server start
```

Then ask as a resident, in another PowerShell window:

```
$env:MCP_TOKEN = python -m services.api mcp-token R0495
node services/mcp-server/scripts/call.ts get_unit_arrears building=CEM unit_id=B-03-04
```

Open a ticket for a fault that did not come as a message, with all three servers running and
`$headers` from above. It waits for the manager like any other draft:

```
$fault = '{"building": "CEM", "unit_id": "B-03-04", "category": "plumbing", "priority": "medium", "summary": "The kitchen tap leaks."}'
Invoke-RestMethod http://127.0.0.1:8010/tickets -Method Post -Body $fault -ContentType "application/json" -Headers $headers
```

Change a ticket's category, priority or status. Approving it is refused if the ticket
changed after the draft. Put the ticket's number in place of 1:

```
$change = Invoke-RestMethod http://127.0.0.1:8010/tickets/1/change -Method Post -Body '{"status": "closed"}' -ContentType "application/json" -Headers $headers
Invoke-RestMethod "http://127.0.0.1:8010/actions/$($change.action_id)/approve" -Method Post -Headers $headers
```

Checks:

```
ruff format --check .
ruff check .
mypy conftest.py data ingest rag eval agent services
pytest
npm --prefix services/mcp-server run check
```

The `agent` and `services` tests need Postgres running and `DATABASE_URL` in your
shell or `.env`.
They create a second database, `strata_test`, and never use the real one. The agent
scenarios do the same with `strata_eval`. Without
`DATABASE_URL` they are skipped.
