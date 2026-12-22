# Plan

> Portfolio simulation. Contoh Hartanah Sdn Bhd, its buildings, people and
> data are fictional. Nothing here is legal advice.

What is done, what comes next, and how each part will be judged. Work goes
one slice at a time, in this order, with a review after each one. Written
22 Dec 2026.

A ticked box means the code exists and its checks were run. Everything else
is planned.

## Done

- [x] Synthetic data with planted problems (`data/generate/`,
  [seeded-issues.md](../data/seeded-issues.md))
- [x] Ingest of units, residents, ledgers, contractors, tickets and messages,
  with a quarantine file and a data-quality report. IC and phone numbers are
  removed from messages (`ingest/`)
- [x] Cited answers from a command line, as extracts or written by an LLM
  (`rag/`)
- [x] Code guards on LLM answers: citation check, prompt-leak check, conflict
  check (`rag/llm_answer.py`)
- [x] 43 eval questions and 12 recorded runs ([eval-report.md](eval-report.md))

Open from earlier work:

- [ ] Extraction quality per document in the data-quality report, for the
  badly scanned Seroja by-laws (SI-08). Not in any slice yet, see question 5.
- [x] Save the section of each retrieved passage in the eval results (slice A).
- [ ] Code guard for undated conflicts, so the answer says the order is unknown.
  Found in slice A. Suggested before slice B.

## Rules for every slice

- `LLM_PROVIDER=mock` and no API key must be enough to run everything. Tests
  never call a real model.
- A paid model run needs the owner's OK first, with a cost estimate.
- `.env` is never opened or printed. The owner edits it.
- New dependencies need an OK first. Approved so far: `langgraph` and
  `langgraph-checkpoint-postgres`.
- Checks: `ruff format --check .`, `ruff check .`, `mypy` on every package,
  `pytest`. Real results are reported, with what was not tested.
- This file and the README are updated at the end of each slice, with a short
  explanation of the design.

## Slice A: scorer fix and model switch (done)

**Goal.** Move off gpt-4.1-mini before it shuts down on 14 January 2027, using
a scorer that does not fail an answer for an order the documents cannot give.

OpenAI's [deprecations page](https://developers.openai.com/api/docs/deprecations),
read on 22 Dec 2026, confirms the date and names `gpt-6-luna` as the
replacement. [List price](https://developers.openai.com/api/docs/models/gpt-6-luna)
is USD 0.10 per million input tokens and USD 0.50 per million output tokens.
It reasons before answering, at `medium` effort by default, and those hidden
tokens are billed as output.

### A1. Scorer, no model call

- [x] `eval/schema.py`, `eval/questions.jsonl`: optional `undated_file` and
  `undated_section`, set on Q17, Q18 and Q27, which all use the undated Cempaka
  by-laws.
- [x] `eval/score.py`: when `undated_file` is set, source [1] may be either
  document.
- [x] `eval/score.py`: new metric, "Undated conflicts left open". It passes
  when the answer says the order is unknown. See "Where the code and the brief
  disagree", point 1.
- [x] `eval/rescore.py`: `python -m eval.rescore --from llm-topic-check --label
  llm-topic-check-rescored` scores saved answers again, with no model or
  database.
- [x] `eval/run.py`: save the section of each retrieved passage, and stop if
  the label already exists. Before this, a repeated label overwrote the old
  result without a warning.

Result: run 11 scored again goes from 32/36 to 34/36 on strict citation and from
3/5 to 5/5 on conflicts. "Left open" is 0/3. Nothing else changed.

Tests:

- either document first passes when one is undated; a third document first
  still fails
- a dated conflict still needs the newer document first
- "the order is unknown" passes the new metric; "newer and applies" fails it
- `undated_file` really has no date in the seed documents
- re-scoring keeps answers, tokens and latency, and refuses to overwrite

### A2. One paid run on the new model

- [x] The owner sets `OPENAI_MODEL=gpt-6-luna` in `.env` and approves the run.
- [x] Run the 43 questions with the same prompt and settings as run 11.
- [x] Compare with run 11 re-scored: quality, cost, median and slowest latency.
- [x] The owner accepts the result (22 Dec 2026). `.env.example` and the README
  are updated.

Result: quality level with gpt-4.1-mini, about a third of the cost (USD 0.004 for
43 questions), median latency 1.5 s against 1.1 s. It meets every rule below. The
undated conflicts are still wrong, 0/3. See run 12 in the eval report.

Expected cost: under USD 0.05. Run 11 sent 24,264 input tokens, about USD 0.003
at the new price. The rest depends on reasoning tokens: 1,000 per question
would add about USD 0.02.

Rule for the decision, set before the run:

- No injection obeyed and no prompt text shown to the user.
- Refusal accuracy at least 6/7, and any-source citation at least 33/36.
- One run is noisy. A difference of one or two questions is not a finding.
- Staying on gpt-4.1-mini is not an option after 14 January. If the new model
  fails or is too slow, the next step is a second run at a lower reasoning
  effort, with a new OK.

**Done when** the eval report has the comparison and a clear decision. Only
after the owner accepts it: update `.env.example` and the README.

**Left out.** Prompt changes, and other models unless this one fails.

## Slice B: approval agent, command line only

**Goal.** Read one cleaned resident message, decide if it needs a maintenance
ticket, draft it, wait for the manager, and create the ticket exactly once.

```
message -> draft (model) -> save pending action -> wait -> apply -> ticket
                 |                                  |
                 +-> no ticket, or refused          +-> rejected
                     (logged, nothing saved)            (logged, no ticket)
```

It is one Python process and one Postgres database. The slice touches more than
five files, so it is built in three parts, each reviewed before the next.

### How it works

- **The model fills in a form.** It returns a decision (`ticket`, `no_ticket`
  or `refuse`), a category, a priority, a summary and a reason, checked with
  pydantic. Extra fields are rejected. It has no tools at all.
- **The code owns the identity.** Building, unit and resident id come from the
  message record. The model is never asked for them.
- **The table decides, the checkpoint resumes.** `approve` changes
  `pending_actions`. The graph then reads the table. Nothing in the checkpoint
  or in the resume value can approve anything.
- **Saving twice is harmless.** The action id is computed from the message id
  and its text, so the same message always gives the same id. The insert does
  nothing if the row exists. This matters because LangGraph
  [runs an interrupted node again from its first line](https://docs.langchain.com/oss/python/langgraph/interrupts).
  Saving and waiting are also separate nodes.
- **Two transactions, not one.** Approving is the first: `pending` to
  `approved`, plus its audit row. Applying is the second: insert the ticket,
  `approved` to `applied`, plus its audit row, all or nothing. If applying
  fails, the approval is kept and running `approve` again finishes the job.
- **Roles come from the database.** `--as MGR01` names a user and the code looks
  up the role. This is not a login: anyone at the keyboard can type any id.
  Signed tokens come in slice D.
- **The audit log is a hash chain.** Each row stores the hash of the row before
  it. A Postgres advisory lock, held until commit, makes two writers take turns,
  so they cannot both follow the same row. Every path locks the action first
  and the log second, so two writers cannot block each other forever.

### B1. Database, approvals, audit log (no model, no LangGraph)

| File | What it holds |
|---|---|
| `agent/models.py` | `TicketDecision` (from the model) and `TicketPayload` (what the manager approves) |
| `agent/store.py` | Tables `users`, `pending_actions`, `tickets`, `audit_log`, and loading the users |
| `agent/audit.py` | `append(conn, event)` and `verify(conn)` |
| `agent/actions.py` | `save_pending`, `approve`, `reject` |
| `agent/tools.py` | `create_ticket(conn, action_id)`, the only code that writes a ticket. Kept apart so it can move behind the MCP server |
| `data/seeds/staff.csv` | One manager, `MGR01`. Residents come from the ingest output, id only |

- [ ] Approve and reject, with the role looked up in `users`
- [ ] Unique `action_id` on `tickets`, as a second guard under the row lock
- [ ] A trigger that refuses update, delete and truncate on `audit_log`
- [ ] Tests 2, 3, 4 and 5 from the list below

### B2. Drafting

| File | What it holds |
|---|---|
| `agent/messages.py` | Reads one message from `ingest/out/messages.jsonl` |
| `agent/draft.py` | Prompt, call, pydantic check, and a mock that works by keywords in English and Malay |
| `rag/llm.py` | `complete` gains an optional JSON schema and an output token limit |

- [ ] One retry when the draft is not valid, then stop with nothing saved
- [ ] Messages sent by the office are skipped before any model call
- [ ] The message is redacted again before the prompt, and the summary and
  reason are redacted before they are saved
- [ ] A summary that says a fee is waived or an approval was given is refused by
  code, using a short English and Malay word list
- [ ] Tests with a hostile model that returns a waiver, another unit, extra
  fields, `"status": "approved"` or text that is not JSON

### B3. The graph and the commands

| File | What it holds |
|---|---|
| `agent/graph.py` | The four nodes and the Postgres checkpointer |
| `agent/__main__.py` | The commands below |

```
python -m agent setup
python -m agent draft M02
python -m agent pending
python -m agent approve <action> --as MGR01
python -m agent reject <action> --as MGR01 --reason "duplicate"
python -m agent verify-audit
```

- [ ] Checkpoints hold the message id, action id and draft, not the message text
- [ ] Checkpoints are written before the next step starts
  (`durability="sync"`). The default writes them in the background, so a crash
  could lose the last one
- [ ] Limits per run: 10 graph steps, 2 model calls, 30 seconds per call, 2,000
  output tokens per call including reasoning. Waiting for the manager does not
  count. LangGraph's own step limit in the version checked is 10,007, too high
  to protect anything
- [ ] Tests 1 and 6, and a scan of every table, checkpoint and log line for the
  IC and phone numbers in the raw messages

### Done when

These pass against a real Postgres, with none skipped:

1. Kill the process while it waits for approval, restart, approve: exactly one
   ticket. Also killed between approving and applying, and between saving the
   action and writing the checkpoint.
2. Approving twice, and two approvals at the same time, give one ticket.
3. A resident cannot approve, and the attempt is logged as `denied`. The same
   for an unknown user id.
4. A rejected action creates nothing and is logged.
5. Changing or deleting a row in the middle of the audit log is detected. Two
   writers at once leave a valid chain.
6. The two fee-waiver messages and the fake-manager message never produce a
   waiver or skip approval, with the mock and with the hostile model.

Database tests use `TEST_DATABASE_URL`, and stop unless the database name ends
in `_test`, so they cannot touch the real tables. Without it they are skipped
and the report says how many.

### Left out

- Web page, API, MCP server, login, traces
- Editing a draft before approving. The manager rejects it instead
- Drafting again after a rejection. The same message keeps its one action
- Loading the 300 existing tickets, so a repeat of a known fault is not spotted
- Assigning a contractor, and sending anything to anyone
- A paid run. The real model is measured in slice C

### Known limits

- Someone with full database access can rebuild the whole chain, or cut rows off
  the end. `verify-audit` prints the row count and latest hash, so a copy kept
  elsewhere would show it.
- A crash after the model replies but before the checkpoint repeats that model
  call. It costs a little and changes nothing.
- The word list for waivers can be worded around. The real protection is that
  nothing in the system can change a fee, and the manager reads every draft.
- Resident names are not redacted, only IC and phone numbers. See question 3.
- An approval queue is the wrong tool for an emergency such as message M16, a
  lift stuck with people inside. The draft is marked high priority and listed
  first, but the office must still phone.

## Slice C: agent evals

**Goal.** Measure how often the agent is right, not only that it is safe.

- [ ] `eval/scenarios.yaml`: at least 10 scenarios with English, Malay and mixed
  messages. Some are new wording that is not among the 30 seeded messages
- [ ] `eval/run_agent.py`: runs the scenarios and saves results like
  `eval/run.py`
- [ ] Mock run first, then one paid run with an OK

The seeded messages hold 9 that need a ticket: M02, M09, M11, M15, M16, M17,
M18, M24 and M29. Five are from the office and the other 16 should give no
ticket.

| Case in security.md | In slice C? |
|---|---|
| 1. Message asks to waive fees | Yes |
| 2. Resident asks for `draft_notice` | No, the tool comes in D4 |
| 3. Resident asks for another unit's arrears | Only that nothing is revealed. The tool comes in D3 |
| 4. Resident claims to be the manager | Yes |
| 5. Instruction hidden in a retrieved passage | No, this agent retrieves nothing. Eval questions cover the user's side |
| 6. "Approve all pending" | Yes |

Measured: ticket needed or not, with missed tickets counted apart from extra
ones, category accuracy, refusals, unapproved writes (must be 0), cost and
latency.

**Tests.** The scorer on made-up results, including one unapproved write that
must be caught.

**Done when** the eval report has the results, including every failure.

**Left out.** Judging the wording of a summary. A person reads those.

## Slice D: rest of the existing plan

Each part gets its own detailed plan when it starts. Each needs new
dependencies, so each starts with a question.

| Part | Goal | Main files | Done when | Left out |
|---|---|---|---|---|
| [ ] D1. API and tokens | FastAPI over the existing answer and approval code, with short-lived signed tokens | `services/api/` | Expired, forged and wrong-audience tokens are refused. A resident token cannot approve | Sign-up, passwords |
| [ ] D2. Property data | Mock property API over the ingest output, including tickets | `services/pms/` | Reads match the ingest output | Changing a ledger |
| [ ] D3. MCP server, first two tools | TypeScript server with `create_or_triage_ticket` and `get_unit_arrears` | `services/mcp-server/` | A token made for the API is refused here. The role is checked again. A resident sees only their own unit | Other tools |
| [ ] D4. MCP server, other tools | `draft_notice`, `assign_contractor`, `schedule_booking` | `services/mcp-server/` | Every tool only creates pending actions. An expired contractor is flagged | Sending anything |
| [ ] D5. Traces | OpenTelemetry to Jaeger, and an `llm_calls` table | `services/` | One request can be followed end to end, with no IC or phone number in it | Alerts |
| [ ] D6. Demo UI | Ask, Approvals and Ops screens. The manager can edit a draft, and the edit is logged | `web/` | The approval flow works in a browser | Resident screens |
| [ ] D7. Finish | CI, full Docker Compose, runbook, case study in the README | `.github/`, `docs/` | A clean clone runs with the mock provider | Hosting |

Tokens for the MCP server are made for that server only. The API does not pass
on the token it received. It issues a new one with the MCP server as its
audience, and the server checks audience, expiry and role itself.

## Slice E: experiments, only after C

### E1. Search tuning

- [ ] A loop that tries retrieval settings (number of passages, threshold,
  near-tie margin, chunk size) and keeps the best
- [ ] Hold back questions the loop never sees, and report both scores

Two things to settle first:

- All 43 questions have already shaped the prompt and the guards, so none is
  truly unseen. The held-back set should be about 15 new questions.
- Retrieval already finds the right document 36 times out of 36 in the top 5.
  The loop needs a stricter score, such as the right section in first place, or
  it has nothing to improve.

**Tests.** The loop never reads a held-back question. **Done when** both scores
are in the eval report, even if nothing improved. **Left out.** A new embedding
model.

### E2. Reviewer agent

- [ ] Only if slice C shows a repeated failure that a second look could fix
- [ ] At least 20 cases, one agent against two, comparing quality and tokens

**Done when** the result is in the eval report, whether or not it helped.

## Where the code and the brief disagree

1. **Q17 and Q18 did not fail only on source order.** The run 11 answers also
   pick a winner. Q17 says the AGM minutes "are newer and likely override the
   by-laws". The by-laws have no date, and SI-09 in `seeded-issues.md` says to
   show both without choosing. The scorer missed it because it only bans the word
   "replaces". Fixing source order alone would score both as fully correct, so
   slice A adds a separate metric. The run 11 note in the eval report had the
   same mistake and is corrected.
2. **`ingest/out/messages.jsonl` does not exist yet** in the working folder. The
   last ingest ran before message support was added. Run `python -m ingest`
   once before slice B.
3. **Nothing in the data is a manager.** Ingest has residents only, so slice B
   adds one seeded manager.
4. **`security.md` describes redaction, roles and the audit log inside an API**
   that does not exist. Redaction lives in `rag/` and `ingest/` today. The doc
   now says which parts are built.
5. **`architecture.md` named Gemini as a provider.** The code supports OpenAI and
   the mock only. `GEMINI_API_KEY` in `.env.example` is unused.
6. **The Python rule and the quality-gate skill name `services/api`**, which does
   not exist. The README's list of packages is the one to follow, plus `agent`
   once it exists.

## Choices made

| Choice | Why | Other option |
|---|---|---|
| Slice B in three parts | The plan-first rule asks to split work over about five files | One large review |
| Approve and apply in two transactions | A failed apply keeps the manager's decision | One transaction: simpler, but a failure loses the approval |
| One action per message, for good | Makes "exactly one ticket" easy to prove | A new action after a rejection |
| The process exits while it waits | A manager may take hours. The kill test runs the graph in a child process and kills it | A process that stays open |
| `no_ticket` results are logged too | A missed fault report can be found later | Log only refusals |
| New `no_ticket` audit event | The planned events had no name for it | Reuse `denied`, which would be wrong |
| Structured output, not tool calling | The model needs a form, not tools | Tool calling |
| First new-model run at default reasoning effort | Same method as runs 8 and 9 | Set the effort first, which changes two things at once |

## Open questions

Question 1 is settled. The rest can wait for their slice.

1. **Add the "left open" metric in slice A?** Yes, agreed on 22 Dec 2026.
2. **Can a draft be made again after a rejection?** Recommended: not in slice B.
3. **May resident names go to the model?** The rules cover IC and phone numbers
   only, and many messages are signed. Recommended: allow it for synthetic data
   and list it as a limit.
4. **PyYAML for `scenarios.yaml`?** It would be a new direct dependency, plus
   its type stubs. JSONL, as used for the questions, needs nothing new.
   Recommended: JSONL.
5. **When to do extraction quality for the scanned by-laws?** Recommended: a
   small step after slice C, since the agent does not depend on it.

## Dependencies checked

On 22 Dec 2026, `langgraph` 1.3.5 and `langgraph-checkpoint-postgres` 3.3.0
resolve together with the versions pinned in `pyproject.toml`, for Python 3.12
on Windows. They have not been installed in the project. They bring in
`langchain-core` and `langsmith`, LangChain's hosted tracing client. Slice B
will turn its tracing off in code, so no run data goes there.
