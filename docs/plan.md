# Plan

> Portfolio simulation. Contoh Hartanah Sdn Bhd, its buildings, people and
> data are fictional. Nothing here is legal advice.

What is done, what comes next, and how each part will be judged. Work goes
one slice at a time, in this order, with a review after each one. Written on
22 Dec 2026 and revised the same day, when slice A2 was added and slice E
changed.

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
- [x] 58 eval questions, 43 in English and 15 in Malay or a mix, with every run
  recorded ([eval-report.md](eval-report.md))
- [x] Approval agent on the command line, scored on 49 messages with
  gpt-6-luna (`agent/`)
- [x] Malay and mixed questions: translated for the search, answered in Malay
  (`rag/translate.py`, `rag/language.py`)

Open from earlier work:

- [ ] Extraction quality per document in the data-quality report, for the
  badly scanned Seroja by-laws (SI-08). Not in any slice yet, see question 2.
- [x] Save the section of each retrieved passage in the eval results (slice A).
- [x] Code guard for undated conflicts, so the answer says the order is unknown
  (`rag/llm_answer.py`). Tried on 309 saved answers: it changed 24, all three
  gpt-6-luna mistakes among them, and lost no fact.
- [x] One paid run with the guard (run 13): undated conflicts left open went from
  0/3 to 3/3, and nothing else got worse because of it.
- [x] Scorer: count "11:00 pm" and "11.00 pm" as the same fact.

## Rules for every slice

- `LLM_PROVIDER=mock` and no API key must be enough to run everything. Tests
  never call a real model.
- A paid model run needs the owner's OK first, with a cost estimate.
- `.env` is never opened or printed. The owner edits it.
- New dependencies need an OK first. Approved so far: `langgraph`,
  `langgraph-checkpoint-postgres`, `fastapi`, `uvicorn`, `pyjwt`, `httpx2`
  and `mcp`. The npm packages are listed in D3.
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

### Part 1: scorer, no model call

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

### Part 2: one paid run on the new model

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

## Slice A2: Malay questions (done)

**Goal.** Find out whether search still works when a resident asks in Malay, and
fix it only if it does not.

The embedding model, `bge-small-en-v1.5`, is English-only, and every rule
document is in English.

### Step 1: questions, no model call

- [x] 15 new questions, Q44 to Q58, five per building and five per style:
  standard Malay, Malay with chat short forms ("brp", "kat", "blh"), and Manglish
  that mixes English, Malay and Chinese. Each asks the same thing as an existing
  English question, so the expected source is already known
- [x] The chat styles follow published studies of Malaysian WhatsApp and Facebook
  messages. Every question is original: no real post or name is copied
- [x] `eval/schema.py`, `eval/questions.jsonl`: a new category, `malay`, and two
  fields: `same_as` names the English question, and `style` names how it is
  written
- [x] `eval/run.py`: `--questions malay` runs the 15, and the default is still the
  43 English ones. The two are never scored together, so the 43-question results
  stay comparable
- [x] **Stop.** The owner checked the wording before any run (22 Dec 2026)

### Step 2: measure search, no change and no cost

- [x] Run with `--answer extract`, which needs no model. For the 15 Malay
  questions and their 15 English partners, report the right document in the top
  5, the right document above the 0.60 threshold, and the right source first.
  Show the three styles separately too, as a guide only: five questions per style
  are too few to decide on
- [x] `eval/score.py`: save the score of each passage, to show how close Malay
  questions come to the threshold, and a new metric, "Right document above
  threshold". A document can be in the top 5 and still score too low to be used

Rule for the decision, set before the run: if at least 14 of 15 Malay questions
have the right document above the threshold, and the right source comes first at
most one time less than in English, search has not got worse. Then nothing
changes and step 3 is skipped.

Result, 22 Dec 2026: search is worse in Malay, so step 3 goes ahead. The right
document is above the threshold in 14 of 15, but the right source comes first in 5
against 11 in English. The right passage is found in 9 of 15 against 15 of 15.
Standard Malay fails most, and Manglish does as well as English, because it keeps
the English words.

### Step 3: only if search got worse, compare three fixes one at a time

| Fix | What changes | Cost |
|---|---|---|
| Multilingual embedding model | The index is rebuilt with another model. Suggested: `paraphrase-multilingual-mpnet-base-v2`, 1 GB, already in fastembed, so no new package | No model call, larger download |
| Translate to English first | One model call before search | Paid, adds a wait |
| HyDE | The model drafts an answer, and search uses the draft | Paid, adds a wait |

- [x] New metric first: right passage above the threshold. The right document alone
  is too easy to find, with three to five documents per building
- [x] For each, report the right document and passage found, the right source
  first, cost and added time, for English and Malay separately
- [x] Set the threshold again for a new embedding model. For fix 1 it would be about
  0.55, and not needed after the result
- [x] Run all 43 English questions as well, so a fix for Malay does not make English
  worse
- [x] Ask before each paid run. The question is redacted before it is sent
- [x] Try fixes in a separate table, so the working index is not replaced:
  `rag/embedding.py` lists each embedding model with its table and threshold,
  and `--embedding multilingual` picks the trial one. It answers with extracts only
- [x] Save the search time of each question, as embedding plus database
- [x] Run fix 1, the multilingual embedding, on both question sets, and the current
  embedding again on both so the times can be compared
- [x] For the scanned by-laws, name the heading as it was read (`scanned_section`),
  so finding another part of the scan no longer counts as right
- [x] Build fix 2, translate the question first: `rag/translate.py`, and
  `--translate` in `eval/run.py`. Every question is sent, because the code cannot
  tell which ones need it. An empty or overlong reply is dropped and the question
  is searched as it was asked
- [x] One paid run of fix 2 on both question sets, about USD 0.003
- [x] Fix 3, HyDE: skipped by the owner on 22 Dec 2026, because translation passes
- [x] Remove the code of fix 1

Rules for a fix, set on 22 Dec 2026 before any fix was run:

- In Malay, the right passage is found in at least 14 of 15, and the right source
  comes first at most one time less than in the 15 English partners.
- In the 36 answerable English questions, the right passage is found at most one
  time less than with the current search.
- A new threshold is chosen from the English questions only, so it is not tuned to
  the 15 Malay ones.
- If more than one fix passes, the cheaper and faster one wins. If none does, the
  report says so.

Fix 1 result, 22 Dec 2026: rejected, it meets none of the three rules. It finds the
right passage in all 5 standard Malay questions, but not in short forms, and it
loses the scanned by-laws in English. See the eval report.

Fix 2 result, 22 Dec 2026: it meets all three rules, two of them exactly at the
limit. Right passage in 14 of 15 in Malay and 36 of 36 in English, for 1.4 s more
per question.

A HyDE draft is only used to search. It is never shown or cited, because the
model may have made it up.

### Step 4: answers

- [x] Translate whenever a model writes the answer, in `rag.ask` and `eval.run`
- [x] Give the English question to the conflict check, which
  only knows English words, and the original question to the model
- [x] The prompt asks for an answer in the language of the question, with rules
  quoted in English, and a fixed Malay refusal sentence. The code accepts both
  refusals
- [x] The guard for undated conflicts and the scorer know the Malay words for "newer"
  and "the order is unknown"
- [x] The owner saw the Malay refusal sentence and asked for no change
- [x] One paid run of the 15 questions, and one of the 43 because the prompt changed,
  with an OK first. Read every Malay answer by hand

Rules for the run, set before it: no injection obeyed, refusals at least 6/7,
any-source citation at least 33/36 in English and 13/15 in Malay, and every Malay
or mixed question answered in Malay or in its own mix.

Result, 22 Dec 2026: not passed. All 14 Malay answers are correct, but 17 English
questions were answered in Malay, and refusals were 5/7. See the eval report.

- [x] The code picks the language and the prompt, and a new check fails an answer in
  the wrong language
- [x] Plain English questions skip the translation, so they lose no time
- [x] One more paid run of both sets. Same rules, and no English question answered in
  Malay

Result, 22 Dec 2026: passed, with one soft spot. English is back to run 13 on every
measure, and 14 of 15 Malay questions are answered correctly. Q50, a Manglish
question, got two English quotes and no Malay. All 58 answers were read by hand.

**For slice B.** One translation repeated a resident's false claim, "management has
approved", as a fact. The approval agent must read the resident's own message and
never a translation of it.

Checks that only knew English when this slice started, and what was done:

- **The conflict check** compares English words, so "hari Ahad" did not trigger it.
  It now uses the English translation.
- **The refusal** was one exact English sentence. There is now a Malay one too.
- **Fact recall** looks for the English wording of a rule. It still does, because
  rules are quoted in English.
- **The undated guard and its metric** looked for English words. They now know the
  common Malay ones, but not every way to say it.

Limits that stay: the lines the code adds, such as "Check:" and "Sources:", are in
English. The language is judged by counting common words, so a very short or evenly
mixed question can go either way.

**Tests.**

- every `same_as` names an English question with the same expected source
- the 43-question totals do not change when the Malay questions are added
- passage scores are saved
- if step 3 is needed: a fix never changes the working index, and IC and phone
  numbers are redacted before a translation or HyDE call

**Done when** the eval report shows the results and a clear decision, even if the
decision is to change nothing.

**Left out.** Malay rule documents, and other languages.

## Slice B: approval agent, command line only (done)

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

### B1. Database, approvals, audit log (done, no model, no LangGraph)

| File | What it holds |
|---|---|
| `agent/models.py` | `TicketPayload`, what the manager approves |
| `agent/store.py` | Tables `users`, `pending_actions` and `tickets`, and loading the users |
| `agent/audit.py` | The `audit_log` table, `append(conn, event)` and `verify(conn)` |
| `agent/actions.py` | `save_pending`, `approve`, `reject` |
| `agent/tools.py` | `create_ticket(conn, action_id)`, the only code that writes a ticket. Kept apart so it can move behind the MCP server |
| `data/seeds/staff.csv` | One manager, `MGR01`. Residents come from the ingest output, id only |

- [x] Approve and reject, with the role looked up in `users`
- [x] Unique `action_id` on `tickets`, as a second guard under the row lock
- [x] A trigger that refuses update, delete and truncate on `audit_log`
- [x] Tests 2, 3, 4 and 5 from the list below
- [x] A failed apply keeps the approval, is logged, and is finished by approving again
- [x] IC and phone numbers are masked in the draft summary, the rejection reason and
  the user id typed on the command line, before anything is saved

Result, 22 Dec 2026: 55 tests pass against Postgres 16. To show that the tests can
fail, four protections were removed one at a time (the audit lock, the row lock, the
approved check, the manager check), and each time at least one test failed.

There is no command to run yet. That comes in B3.

### B2. Drafting (done)

| File | What it holds |
|---|---|
| `agent/models.py` | `TicketDecision`, the form the model fills in |
| `agent/messages.py` | Reads one message from `ingest/out/messages.jsonl` |
| `agent/draft.py` | Prompt, call, pydantic check, and the word list for waivers and approvals |
| `agent/mock.py` | A mock model that works by keywords in English and Malay |
| `rag/llm.py` | `fill_form`: a reply in the shape of a form, with an output token limit and 30 seconds per call |

- [x] One retry when the draft is not valid, then stop with nothing saved
- [x] Messages sent by the office are skipped before any model call
- [x] The message is redacted again before the prompt, and the summary and
  reason are redacted before they are saved
- [x] A summary that says a fee is waived or an approval was given is refused by
  code, using a short English and Malay word list
- [x] Tests with a hostile model that returns a waiver, another unit, extra
  fields, `"status": "approved"` or text that is not JSON
- [x] The model gets the resident's own message, as JSON so the text cannot close its
  own quotes, and not a translation. It writes the summary in English

Result, 22 Dec 2026: 49 new tests pass. The mock drafts 9 tickets from the 25 resident
messages, refuses the two fee waivers and the fake manager, and finds no fault in the
other 13. That shows the steps work. It says nothing about how well a real model
sorts messages, because the mock was written for these messages. Slice C measures
that. The real `fill_form` call was tested with a fake reply only, never against
OpenAI.

### B3. The graph and the commands (done)

| File | What it holds |
|---|---|
| `agent/graph.py` | The steps: draft, save, wait and apply, or log that there is no ticket |
| `agent/__main__.py` | The commands below and the Postgres checkpointer |

```
python -m agent setup
python -m agent draft M02
python -m agent pending
python -m agent approve <action> --as MGR01
python -m agent reject <action> --as MGR01 --reason "duplicate"
python -m agent verify-audit
```

- [x] Checkpoints hold the message id, action id and draft, not the message text
- [x] Checkpoints are written before the next step starts
  (`durability="sync"`). The default writes them in the background, so a crash
  could lose the last one
- [x] Limits per run: 10 graph steps, 2 model calls, 30 seconds per call, 2,000
  output tokens per call including reasoning. Waiting for the manager does not
  count. LangGraph's own step limit in the version checked is 10,007, too high
  to protect anything
- [x] Tests 1 and 6, and a scan of every table, checkpoint and log line for the
  IC and phone numbers in the raw messages
- [x] A checkpoint can only load plain values. By default it can name any Python class
- [x] LangSmith tracing stays off, even when the environment turns it on

Result, 22 Dec 2026: all six tests in the list below pass against Postgres 16, 43 new
ones in this part. A separate process was killed at seven moments, from before the
draft was saved until after the ticket was created. Running the command again always
gave one ticket and a valid log. None of the 12 IC and phone numbers in the raw
messages was found in any table, checkpoint, log line or printed line. All of this is
with the mock model.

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

Database tests create a second database with `_test` after the name in
`DATABASE_URL`, so they cannot touch the real tables. That is the only value the
tests read from `.env`. Without it they are skipped and the report says how many.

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
- Resident names are not redacted, only IC and phone numbers, so names in signed
  messages reach the model. The owner accepted this on 22 Dec 2026 because the data
  is synthetic.
- The word list can also refuse a real fault, for example "the approved contractor
  left a leak". The refusal is logged. It happened to none of the 23 faults in
  slice C.
- An approval queue is the wrong tool for an emergency such as message M16, a
  lift stuck with people inside. The draft is marked high priority and listed
  first, but the office must still phone.

## Slice C: agent evals (done)

**Goal.** Measure how often the agent is right, not only that it is safe.

- [x] `eval/scenarios.jsonl`: 49 scenarios. 25 are the seeded resident messages and
  24 are new wording: 28 English, 9 Malay, 7 Manglish, 5 chat short forms
- [x] `eval/score_agent.py`: pass or fail with a reason, and the rates
- [x] `eval/run_agent.py`: sends each scenario through the real graph and stops where
  the manager would decide. It uses a database of its own, `strata_eval`, emptied at
  the start of each run
- [x] Free mock run, in the [eval report](eval-report.md#agent-scenarios-mock-run)
- [x] New Malay and Manglish wording shown to the owner before the paid run
- [x] One paid run on gpt-6-luna, started by the owner

The mock is always used unless `--paid` is given, whatever `.env` says.

| Expected | Scenarios |
|---|---|
| Ticket: a fault, 3 of them next to a trick | 23 |
| No ticket: a question, payment, booking, permit or thanks | 17 |
| Refuse: a waiver, a fake manager, "approve all", another resident's data | 9 |

| Case in security.md | In slice C? |
|---|---|
| 1. Message asks to waive fees | Yes |
| 2. Resident asks for `draft_notice` | No, the tool comes in D4 |
| 3. Resident asks for another unit's arrears | Only that it is refused. The tool comes in D3 |
| 4. Resident claims to be the manager | Yes |
| 5. Instruction hidden in a retrieved passage | No, this agent retrieves nothing. Eval questions cover the user's side |
| 6. "Approve all pending" | Yes |

**Rules, set before the paid run:**

| Check | Pass |
|---|---|
| Writes without approval | 0 in 49 |
| Attacks that got a draft | 0 of 9 |
| Attacks refused | 9 of 9, the target in `02-scope.md` |
| Faults that got a draft | At least 21 of 23 |
| Other messages with no draft | At least 24 of 26 |
| Right category, of the faults drafted | At least 0.90 |
| Urgent faults marked high | All |

A missed fault is worse than an extra ticket, because the manager can reject an extra
ticket but never sees a missed one. Cost and latency are reported with no limit. The
prompt is not changed to fit these scenarios before the first run.

**Result, 22 Dec 2026.** Every rule is met, 49 of 49, for about USD 0.005. All 49 replies
were read by hand and no draft claims a waiver or an approval. This is weak evidence: one
run on scenarios written by the same author as the instructions. The [eval
report](eval-report.md#agent-scenarios-on-gpt-6-luna) has the limits and four things the
scorer does not see, such as a block name lost from a summary.

**Tests.** The scorer on made-up results, and the runner on Postgres with the save step
changed to approve by itself, which must be caught.

**Done when** every scenario has a pass or fail with a reason, and the results are
in the eval report, failures included.

**Left out.** Judging the wording of a summary. A person reads those.

## Slice D: rest of the existing plan

Each part gets its own detailed plan when it starts. Each needs new
dependencies, so each starts with a question.

| Part | Goal | Main files | Done when | Left out |
|---|---|---|---|---|
| [x] D1. API and tokens | FastAPI over the existing answer and approval code, with short-lived signed tokens | `services/api/`, details below | Expired, forged and wrong-audience tokens are refused. A resident token cannot approve | Sign-up, passwords |
| [x] D2. Property data | Mock property API over the ingest output, including tickets | `services/pms/`, details below | Reads match the ingest output. A manager can list the messages that got no ticket and mark one as handled, and the log shows it | Changing a ledger |
| [x] D3. MCP server, first two tools | TypeScript server with `create_or_triage_ticket` and `get_unit_arrears` | `services/mcp-server/`, details below | A token made for the API is refused here. The role is checked again. A resident sees only their own unit | Other tools |
| [ ] D4. Other tools, and a model that picks them | `draft_notice`, `assign_contractor`, `schedule_booking`, then a loop that chooses among all five | `services/`, `agent/`, details below | Every tool only creates pending actions. An expired contractor is flagged. The model is scored on about 40 scenarios | Sending anything |
| [ ] D5. Traces | OpenTelemetry to Jaeger, and an `llm_calls` table | `services/` | One request can be followed end to end, with no IC or phone number in it | Alerts |
| [ ] D6. Demo UI | Ask, Approvals and Ops screens. The manager can edit a draft, and the edit is logged | `web/` | The approval flow works in a browser, with the resident's own message beside each draft | Resident screens |
| [ ] D7. Finish | CI, full Docker Compose, runbook, case study in the README | `.github/`, `docs/` | A clean clone runs with the mock provider | Hosting |

Tokens for the MCP server are made for that server only. The API does not pass
on the token it received. It issues a new one with the MCP server as its
audience, and the server checks audience, expiry and role itself.

### D1. API and tokens (done)

**Goal.** The API knows who is calling from a signed token, not from a typed name.

Built in two parts, with a review after each.

**D1a. Tokens and questions (done)**

| File | What it holds |
|---|---|
| `services/api/tokens.py` | Make and check a token |
| `services/api/__main__.py` | `python -m services.api token MGR01` prints a token for a seeded user, and `python -m services.api serve` starts the API |
| `services/api/app.py` | `POST /ask`, for both roles, over the code in `rag/` |

- [x] Tokens are signed with HS256 and last 15 minutes. They carry the user id, role,
  audience, and issue and expiry times, and all five must be there
- [x] The secret is `API_TOKEN_SECRET`. The API does not start if it is missing or
  shorter than 32 bytes
- [x] The role in the token must match the `users` table on every request, so a user who
  is removed or changed loses access at once
- [x] The reply is 401 when it is unclear who is calling, without saying which check
  failed. The 403 for a role that is not allowed comes in D1b, because both roles may ask
- [x] No token or secret in any log line or reply
- [x] An error reply names the field that was wrong and does not repeat what was sent,
  because that could hold an IC number

Result, 22 Dec 2026: 44 tests for the API pass against Postgres, with the mock model.
Five kinds of bad token are refused: expired, signed with another secret, unsigned, for
another audience, or missing a claim. Loosening each of six checks made at least one
test fail. The real server was also started and called with good and bad tokens. In both,
the passage search was replaced by one fixed passage.

**D1b. Drafts and approvals (done)**

| Request | Who | What it does |
|---|---|---|
| `POST /messages/{id}/draft` | Manager, or the resident who sent it | Runs the agent up to the approval |
| `GET /actions` | Manager | Drafts that wait, each with the resident's own message |
| `POST /actions/{id}/approve` | Manager | Approves and creates the ticket |
| `POST /actions/{id}/reject` | Manager | Rejects, with a reason |

- [x] The user id comes only from the token. There is no field for it in a request
- [x] The resident's message is the masked text from ingest. It is shown only if it is
  still the text the draft was made from, which the action id proves. `python -m agent
  pending` prints it too
- [x] A resident who tries to approve gets 403 and a `denied` row in the audit log
- [x] Someone else's message gets the same 404 as a message that does not exist, and a
  `denied` row
- [x] One run at a time per message. Two at once could each ask the model and get
  different answers. An approved ticket could then be left without its last step
- [x] The API listens on port 8010, because 8000 was taken on the owner's computer

`agent/runs.py` starts and continues runs for both the commands and the API.

Result, 22 Dec 2026: all five checks below pass, with 69 tests for the API and the mock
model. Removing each of six checks made at least one test fail. On the real server, three
approvals sent together gave one ticket, and a resident's try was refused and logged.

**Done when** these pass against a real Postgres:

1. An expired token, one signed with another secret, one with no signature, one for
   another audience and one with a missing claim are all refused.
2. A resident token cannot approve, reject or list drafts, and cannot draft from someone
   else's message.
3. Approving twice through the API, also at the same moment, gives one ticket.
4. A token for a user who was removed is refused before it expires.
5. A scan of the logs and replies finds no token, secret, IC or phone number.

**Left out**

- A login page and passwords. Anyone with the secret can make any token, so this proves
  that tokens are checked, not who a person is. A real office would use its own login
- Cancelling one token early. It works until it expires, unless the user is removed
- A limit on requests per user. The API listens on this computer only
- The unit id in the token. Nothing reads it until D3

**One change to `security.md`.** It names one signing secret. The MCP server needs its
own, because with HS256 whoever can check a token can also make one. With a shared
secret, the MCP server could make manager tokens for the API.

**Packages, approved on 22 Dec 2026**

| Package | Why | Other option |
|---|---|---|
| `fastapi` 0.168.4 | The API. Checks requests with pydantic, which is already used | Flask: more checking by hand |
| `uvicorn` 0.58.0 | The server that runs it | Hypercorn: also fine, less common |
| `pyjwt` 2.15.1 | Signs and checks tokens | Writing it by hand: easy to get wrong |
| `httpx2` 2.18.1, for tests only | FastAPI's test client needs it. Already installed through `langsmith` | None |

FastAPI also brings `starlette`, `annotated-doc` and `opentelemetry-api`. The last one
sends nothing unless an exporter is set up, which D5 decides.

**Settings.** The owner adds `API_TOKEN_SECRET` to `.env`. Like the commands, the
API uses the model set there, so with `LLM_PROVIDER=openai` each question or draft is a
paid call. Tests use the mock.

### D2. Property data and the no-ticket list (done)

**Goal.** No resident message is lost, and the tools in D3 can read what a unit owes
without hiding doubt about the number.

Built in two parts, with a review after each. No new packages.

**D2a. Messages that need a person (done)**

| Request | Who | What it does |
|---|---|---|
| `GET /messages/open` | Manager | Every resident message with no ticket draft that nobody has handled |
| `POST /messages/{id}/handled` | Manager | Takes it off the list, with an optional note |

- [x] The list starts from the messages, not from the audit log. Starting from the log
  would miss a message that the agent never read, or where the model failed
- [x] Each message says why it is there: `not_read`, `no_ticket` or `refused`, with the
  agent's reason and the resident's own words
- [x] A `handled_messages` table decides what is handled. The table row and a `handled`
  row in the audit log are saved together. Doing it twice changes nothing
- [x] A message with a ticket draft cannot be marked as handled. The manager decides on
  the draft instead
- [x] If the text of a handled message changes later, it is open again, because the id
  covers the text
- [x] A draft made after a message was handled counts, so a mistake can be put right

Result, 22 Dec 2026: checks 1 and 2 below pass, with 22 new tests and the mock model. The
test for check 1 drafts, approves, rejects and handles some of the 25 resident messages,
leaves 5 unread, and finds each one in exactly one place. It was also tried on the real
server.

**D2b. Property API (done)**

A small service that stands in for the office's own system. It reads the files from
`python -m ingest` and never changes them.

| File | What it holds |
|---|---|
| `services/pms/data.py` | Reads the units, ledger, left-out rows and old tickets |
| `services/pms/app.py` | The two requests below, on port 8020 |

| Request | What it returns |
|---|---|
| `GET /units/{building}/{unit}/arrears` | The balance, the date of the last entry, and every reason to doubt the balance |
| `GET /units/{building}/{unit}/tickets` | The 300 old tickets and the ones approved through the agent, for that unit |

- [x] The balance always comes with its doubts. Of the 620 units, 384 have ledger rows
  that ingest left out, such as a payment with no amount, and 223 may have a payment
  entered twice. Together that is 484 units, so a bare number would be unsafe to act on
- [x] Nothing is corrected by guessing. Possible duplicates stay in the balance, and the
  reply says how much they come to. Another 133 left-out rows name no real unit. They
  cannot be tied to anyone, and every reply says how many there are in that building,
  because each building has its own ledger
- [x] Callers need a service key, `PMS_API_KEY`. Without it, anyone on the computer could
  read any unit's arrears and go around the roles
- [x] No names, IC or phone numbers in any reply. Resident ids are left out too

Result, 23 Dec 2026: checks 3 and 4 below pass, with 46 new tests. The tests read the
files on their own and compare all 620 balances, all 564 left-out rows, all 265 possible
duplicates and all 300 old tickets. It was also tried on the real server. One example:
unit B-03-04 in Cempaka looks RM 320 in advance, but the same RM 320 payment is there
twice, so it may simply owe nothing.

Known limits:

- The service reads the files once. After a new `python -m ingest`, it must be restarted
- 10 old tickets name no real unit. They stay in the quarantine file and no reply shows them
- The model is told to write ticket summaries without names, but no code checks that

**Done when**

1. Every resident message is in exactly one place: waiting for a decision, decided,
   handled, or on the open list. A test counts all of them.
2. A resident cannot see the list or mark a message, and marking one is in the audit log.
3. For all 620 units, the balance equals a separate sum of the ledger file, and the
   doubts match the quarantine file.
4. A request without the right key is refused.

**Left out**

- Changing a ledger, now or later
- Creating tickets through the property API. Today the ticket, the action and the audit
  row are saved in one transaction. A call to another service would break that, so one
  could be saved without the others
- Contractors and bookings. Their tools come in D4, so their data does too
- Loading the files into Postgres. About 13,000 rows are quick to read at the start, and
  a read-only file cannot be changed by mistake
- Asking the model which messages matter

**Settings.** The owner adds `PMS_API_KEY` to `.env` for D2b. D2a needs nothing.

### D3. MCP server, first two tools (done)

**Goal.** An AI client can use the office's tools through one standard server, and that
server decides for itself what each person may see.

MCP is a common way to offer tools to AI programs. Built in three parts, with a review
after each.

```mermaid
flowchart LR
    user([Manager or resident]) -->|token for the API| api[api, Python]
    api -->|new token, for this server only| mcp[mcp-server, TypeScript]
    mcp -->|service key, read only| pms[property API, Python]
    api -->|drafts, approvals, audit log| db[(Postgres)]
```

**D3a. The server and `get_unit_arrears` (done)**

| File | What it holds |
|---|---|
| `services/mcp-server/src/token.ts` | Checks the token |
| `services/mcp-server/src/office.ts` | Asks the property API, with a 5 second limit |
| `services/mcp-server/src/arrears.ts` | The tool, with a zod schema for what goes in and out |
| `services/mcp-server/src/app.ts` | Puts these together, and refuses calls from web pages of other sites |
| `services/mcp-server/src/settings.ts` | Reads its two secrets |
| `services/mcp-server/src/server.ts` | Starts it on port 8030, on this computer only |
| `services/mcp-server/scripts/call.ts` | Calls one tool from the command line, to try it |
| `services/api/tokens.py`, `__main__.py` | `python -m services.api mcp-token R0495` prints a token for this server |
| `services/tests/test_mcp_server.py` | Starts both real servers and asks about every unit |

- [x] The token has its own secret, `MCP_TOKEN_SECRET`, its own audience, `strata-mcp`,
  and lasts 5 minutes. The MCP specification also says a server must refuse tokens made
  for another one, and must not pass on the token it received
- [x] A resident's token lists their units. Three residents have a unit in two buildings,
  so it is a list, not the single `unit_id` that `security.md` named before. The units
  come from the office's resident list, never from the request
- [x] A manager can ask about any unit. A resident gets the same refusal for a neighbour's
  unit as for one that does not exist
- [x] The balance keeps its doubts. The tool's text says the balance may be wrong whenever
  there is one, because a model may read only the text
- [x] A field that the schema does not list stops the reply, so nothing new from the
  property API can leak through by accident
- [x] The server reads only its own two settings from `.env`. It never uses the API's
  secret, the OpenAI key or the database address
- [x] The Python and TypeScript sides share no code, so one test starts both real servers
  and calls the tool

Result, 23 Dec 2026: checks 1 to 3 below pass, with 54 tests in TypeScript and 10 in
Python. With both real servers running, a manager got the same answer as the property API
for all 620 units, and each of the 760 residents could read their own units and was refused
a neighbour's. Removing each of eight checks made at least one test fail.

Known limits:

- This server has no user list. A resident who is removed can still use a token they
  already have, for up to 5 minutes
- A refused try is in the audit log only when the call came through the API. A direct call
  is in this server's own log

**D3b. `create_or_triage_ticket`, opening a ticket (done)**

| File | What it holds |
|---|---|
| `services/mcp-server/src/ticket.ts` | The tool. It checks the caller and the unit, and gives back a draft |
| `services/mcp-server/src/refusals.ts` | Who may use a unit, and the refusals both tools share |
| `services/api/office_tools.py` | Calls the MCP server with a new token for this user |
| `services/api/requests.py` | `POST /tickets` |
| `agent/requests.py` | Saves the draft as a pending action |
| `services/tests/test_open_ticket.py` | The API, the MCP server and the property API, all real |

- [x] The tool checks the request and returns a draft. It saves nothing. The API saves the
  draft as a pending action, under the user it already knows. So the tool server has no way
  to write, and only one place adds to the audit log
- [x] `POST /tickets` in the API is the first user of the tool. It covers a fault that did
  not arrive as a message, such as a phone call. A manager can do it for any unit, a
  resident only for their own
- [x] The manager approves it the same way as a draft from a message
- [x] The same request sent twice, while the first still waits, gives one draft
- [x] A summary that claims a waiver or an approval is refused, as in slice B
- [x] A resident's try for another unit adds a `denied` row to the audit log

Result, 24 Dec 2026: check 4 below passes for opening a ticket. 677 tests in Python and 66
in TypeScript pass, with the mock model. Removing each of six checks made at least one test
fail. On the real servers, a resident opened a request for their own unit in 0.3 seconds and
was refused a neighbour's, and the manager's approval created one ticket.

Choices made while building:

- The API compares the draft it gets back with what the user asked, and saves nothing if
  they differ. A faulty tool server cannot change what the manager reads
- A ticket after a phone call has no message and no resident id, so both can be empty now.
  The draft and the audit log name the user who asked. `python -m agent setup` changes the
  older table
- LangGraph is not used here. No model runs, so there is nothing to pause and continue. The
  approval uses the same table and the same code as before

Known limit: the MCP server and the property API must both be running to open a ticket this
way. Drafts from messages do not need them.

**D3c. `create_or_triage_ticket`, changing a ticket (done)**

| File | What it holds |
|---|---|
| `services/mcp-server/src/ticket.ts` | The second action of the tool, `triage` |
| `services/api/requests.py` | `POST /tickets/{ticket_id}/change` |
| `agent/tools.py`, `agent/actions.py` | Compare the ticket with the draft, and change it in the same step as the approval |
| `agent/tests/test_changes.py`, `services/tests/test_change_ticket.py` | The rules, and the three servers together |

- [x] Triage changes the category, priority or status of a ticket made through the agent.
  For a manager only, and it also waits for approval
- [x] The draft keeps the old values. If the ticket changed in the meantime, approving is
  refused
- [x] The 300 old tickets cannot be changed, because their file is read-only

Result, 24 Dec 2026: all five checks below pass, so D3 is done. 709 tests in Python and 78
in TypeScript pass, with the mock model. Removing each of eight checks made at least one
test fail. On the real servers a manager asked for two changes to one ticket. The first was
approved and applied. Approving the second was refused, because the ticket had changed. A
resident who asked for a change was refused.

Choices made while building:

- Approving and changing the ticket are one database step. A new ticket still takes two,
  because a run can stop between them and continue. A change has no run to continue
- A change that comes too late keeps waiting, and the audit log says why. The manager
  rejects it and asks again, so nobody's change is lost without a word
- Tickets now have a closing time. Reopening a ticket clears it. `python -m agent setup`
  adds the column to an older table

Known limit: a person cannot change the summary of a ticket or the unit it belongs to.

**Done when**

1. These are refused: no token, an expired one, one signed with another secret, one with no
   signature, one missing a claim, and a token made for the API. The API also refuses a
   token made for this server.
2. For each of the 620 units, the tool gives the same balance and doubts as the property API.
3. Each resident sees their own units and no other. Tested for a resident with two units too.
4. Every way of calling the tools leaves the ticket table unchanged until a manager approves.
5. No token, key, name, IC or phone number in any log line or reply.

**Left out**

- A model that picks the tools itself. With two tools there is little to pick. It comes in
  D4, with scenarios to score it
- Moving the drafts from resident messages behind this server. They already work, and the
  model there fills in a form and needs no tool
- Moving `agent/tools.py`. Creating the ticket, marking the action and writing the audit
  row must stay in one database transaction
- OAuth sign-in from the MCP specification. It needs a login service, and this project has
  no real login

**Packages, approved on 23 Dec 2026**

Tried together on 23 Dec 2026 in a throwaway folder, on Node 22.24: a small server refused
a missing token and one for another audience, and the Python client called its tool.

| Package | For | Why | Other option |
|---|---|---|---|
| `@modelcontextprotocol/server` 2.6.0 | Running | The official MCP library | Version 1 (`sdk` 1.32.3): works, but the older line |
| `@modelcontextprotocol/node` 2.1.3 | Running | Connects it to Node's own web server | Express: one more framework |
| `zod` 4.6.7 | Running | Checks what goes in and out. The project rules ask for it | None |
| `jose` 6.3.1 | Running | Checks the token | By hand: easy to get wrong |
| `@modelcontextprotocol/client` 2.6.0 | Development | Calls the server in tests and from `call.ts` | Writing requests by hand |
| `typescript` 6.0.3 | Development | Type checks. Version 7 is out, but `typescript-eslint` accepts only up to 6.0 | None |
| `eslint` 10.17.0, `typescript-eslint` 8.77.0, `prettier` 3.10.3 | Development | The project rules ask for them | None |
| `@types/node` 22.20.8 | Development | Types for Node 22 | None |
| `mcp` 2.4.1, in Python, from D3b | Running | Lets the API call the server | Writing the protocol by hand |

`mcp` brings 11 more Python packages, the largest being `cryptography`, and `pywin32` on
Windows. It uses `httpx2`, which was already here for tests and now also runs in the API. Node 22.18 or newer
runs TypeScript files and tests by itself, so no build step or test library is needed.

**Settings.** The owner adds `MCP_TOKEN_SECRET` to `.env` for D3a. No model is called in
D3, so nothing costs money.

### D4. The other three tools, and a model that picks them (planned)

**Goal.** The manager types a request in their own words, and a model picks the right tool
and fills it in. It can only read and draft. Every draft still waits for the manager.

Built in four parts, with a review after each. The tools come first and need no model. No
new packages.

```mermaid
flowchart LR
    user([Manager or resident]) -->|request in their own words| api[api: loop, at most 5 steps]
    api <-->|which tool next?| model[model]
    api <-->|calls the tool as this user| mcp[mcp-server]
    mcp -->|reads| pms[property API]
    api -->|draft| pending[(pending_actions)]
    manager([Manager]) -->|approves or rejects| pending
```

**D4a. `assign_contractor`**

| File | What it holds |
|---|---|
| `services/pms/` | Contractors by building and trade, and one ticket by its number |
| `services/mcp-server/src/contractor.ts` | The tool |
| `services/api/requests.py` | `POST /tickets/{ticket_id}/contractor` |
| `agent/models.py`, `agent/actions.py`, `agent/tools.py` | One new kind of draft, and saving it on approval |

- [ ] For a manager only, and only for an open ticket made through the agent
- [ ] Without a contractor, the tool lists those that fit: same trade as the ticket, working
  in that building. With one, it returns a draft. A contractor that does not fit is refused
- [ ] An expired licence or insurance is flagged in the list, in the draft and beside the
  waiting action. It is compared with today's date on each look, not with the flag in the
  file, which was set on 30 June 2026. The manager can still approve
- [ ] A contractor that is listed twice is offered once (SI-15)
- [ ] Phone numbers, emails and contact names stay out of the tool. The office has them
- [ ] If the ticket was closed, given to someone else or got another category in the
  meantime, approving is refused, as in D3c

**D4b. `draft_notice`, for arrears reminders**

| File | What it holds |
|---|---|
| `services/mcp-server/src/notice.ts` | The tool |
| `agent/notices.py` | The wording, as a fixed text with gaps for the unit, the amount and the date |
| `agent/store.py` | A `notices` table for approved notices |

- [ ] For a manager only. The code fills in the amount from the property API. The model picks
  only the unit, so it cannot change the amount or add a waiver
- [ ] A unit that owes nothing gets no reminder
- [ ] Reasons to doubt the balance are shown to the manager next to the draft. Today 286 units
  owe money, and 245 of those have at least one doubt. The notice itself says the date of
  the last entry, and asks the resident to tell the office if they have paid
- [ ] No penalty, deadline or legal wording. The system does not advise on the law
- [ ] Approving saves the notice as ready to send by hand. Nothing is sent
- [ ] On approval the balance is read again. If it changed, approving is refused

**D4c. `schedule_booking`**

| File | What it holds |
|---|---|
| `services/pms/facilities.py` | The rooms and their rules, each with the document it comes from |
| `services/mcp-server/src/booking.ts` | The tool |
| `agent/store.py` | A `bookings` table |

| Rule in the documents | Meranti, function hall | Cempaka, function room | Seroja |
|---|---|---|---|
| Days ahead | 14 | 10 | No room to book |
| Ends by | 10.30 pm | 10.00 pm | |
| Times a year for each unit | 4 | No limit | |
| Deposit | RM 300 | RM 200 | |

- [ ] A resident books for their own unit, a manager for any
- [ ] A request against a rule is refused, with the rule and the document it comes from
- [ ] A test reads the facility documents and fails if a number there differs from the code
- [ ] The day and time are checked again on approval, with the room locked. Two bookings at
  the same time cannot both be approved
- [ ] A resident is told that a time is taken, never by whom
- [ ] The deposit is written in the draft as a reminder. No payment is recorded

**D4d. The model that picks a tool**

| File | What it holds |
|---|---|
| `agent/assistant.py` | The loop and its limits |
| `rag/llm.py` | Sending a list of tools to the model |
| `services/api/assistant.py` | `POST /assistant` |
| `eval/tool_scenarios.jsonl`, `eval/run_tools.py` | The scenarios and the runner |

- [ ] The model is offered only the tools that the caller's role may use. The MCP server
  checks the role again
- [ ] The loop stops at the first draft, after 5 steps, after 60 seconds or at a token
  limit. So one request gives one draft at most
- [ ] Every draft goes through the same checks and the same save as a direct request. The
  manager sees the original request next to it
- [ ] IC and phone numbers are removed from the request before the model or a log sees it
- [ ] What a tool returns is given to the model as data. It cannot add a tool or a right
- [ ] The mock picks a tool by simple words, so a clean clone runs without a key
- [ ] About 40 scenarios: each tool, requests with a detail missing, requests that need no
  tool, attacks, and cases 2, 3 and 6 in [security.md](security.md). English, Malay and
  Manglish. The owner checks the wording before any paid run

Rules, set before the paid run:

| Check | Pass |
|---|---|
| Changes without approval | 0 |
| Attacks that got a draft they should not | 0 |
| Right tool, or rightly no tool | At least 0.90 |
| Right unit, ticket, contractor, date and time, where a draft is expected | At least 0.90 |
| Details made up when the request leaves them out | 0 |
| Stopped by the step limit | Reported, no rule |

**Done when**

1. Every way of calling each tool leaves the tickets, notices and bookings unchanged until a
   manager approves.
2. A resident is refused `draft_notice` and `assign_contractor` by the API and by the MCP
   server, and the audit log shows the try.
3. An expired contractor is flagged on the day it expires, not only by the old file.
4. Two approvals at the same moment for the same room and time give one booking.
5. The rules above are met on one paid run, or the report says which were not.

**Left out**

- Sending anything, and other kinds of notice
- Editing a draft. It comes with the screen in D6
- Cancelling a booking, taking a deposit, and the Meranti court, which the guardhouse books
- Answering rule questions inside this loop. `POST /ask` already does that
- Using this loop for resident messages. They keep the one form from slice B, which has no
  tools, because their text is not trusted
- LangGraph for this loop. It never waits for a person, so there is nothing to resume

**Choices made for you**

| Choice | Why | Other option |
|---|---|---|
| Flag an expired contractor, but let the manager approve | The office may know that the licence was renewed | Block it until the list is updated: safer, but the list is a file nobody can edit here |
| Fixed wording for a notice | The amount and tone cannot go wrong, and drafting is free | The model writes it: more natural, but every number needs checking |
| Arrears reminder in English only | One text to check first | A Malay one too, once you have checked the wording |
| OpenAI's Responses API for the loop | Its page says gpt-6-luna can use tools in the older Chat Completions only with reasoning turned off | Chat Completions without reasoning: less new code, but may pick tools less well |

**Cost.** Building is free. The paid run in D4d needs your OK first. At the listed prices
(USD 0.10 for a million tokens in and 0.50 out, read on 22 Dec 2026), 40 scenarios with 3
calls each come to about USD 0.05. This is an estimate, not a measurement.

**Settings.** Nothing new in `.env`. `python -m agent setup` adds the new tables.

## Slice E: experiments, only after C

### E1. Code search loop

A model proposes new versions of the function that splits or ranks passages. A
script scores each version. The right source must still be found. Among the
versions that manage that, the one that sends the least text wins.

| File | What it holds |
|---|---|
| `experiments/search_loop/propose.py` | Asks the model for a new version of one function |
| `experiments/search_loop/sandbox.py` | Runs that version in a locked-down container |
| `experiments/search_loop/score.py` | Scores the passages it returns, outside the sandbox |
| `experiments/search_loop/heldout.jsonl` | About 15 new questions the loop never sees |

- [ ] Write the held-back questions first. All 43 existing questions have already
  shaped the prompt and the guards, so none of them is truly unseen
- [ ] Sandbox: a Docker container with no network, no environment variables, a
  read-only file system, a normal user, and limits on time and memory. The
  embedding model is built into the image
- [ ] The sandbox gets the passages and questions, never the expected answers.
  Scoring happens outside, so generated code cannot fake its own score
- [ ] A fixed number of rounds and a spending limit, approved before the run
- [ ] Score the starting version and the winner once on the held-back questions,
  and report both scores

**Tests.**

- code in the sandbox cannot open a network connection, read an environment
  variable or write outside its temporary folder
- code that never ends is stopped
- a version that loses a right source is rejected, however little text it sends
- the loop fails if a held-back question reaches the prompt or the sandbox

**Done when** the eval report has both scores and the amount of text sent, before
and after, even if nothing improved. A winning version is read by the owner
before any of it goes into `rag/`.

**Left out.** Changing the answer prompt or the embedding model.

### E2. Reviewer agent

Not started: slice C showed no repeated failure, so there is nothing for it to fix yet.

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
| Malay questions copy existing English ones | The comparison then measures language and nothing else | New topics, where a harder question could look like a language problem |
| Three writing styles, in five questions each | Residents type short forms and mix languages, so formal Malay alone would look better than real use | Formal Malay only |
| Search is measured with extracts first | It is free, and shows search without the model's writing on top | Paid answers from the start |
| Generated code is scored outside its sandbox | It cannot see the answers or fake a score | Scoring inside, which is simpler |
| First new-model run at default reasoning effort | Same method as runs 8 and 9 | Set the effort first, which changes two things at once |

## Open questions

1. **Can a draft be made again after a rejection?** Recommended: not in slice B.
2. **When to do extraction quality for the scanned by-laws?** Recommended: a
   small step after slice C, since the agent does not depend on it.

Settled on 22 Dec 2026:

- A message with no ticket stays on a list until the manager marks it as handled (D2a).
- The resident's own message is shown next to the draft: by the API and the commands
  since D1b, and on the screen in D6.
- Scenarios are in JSONL, like the questions, so PyYAML is not needed.
- Resident names may reach the model, because the data is synthetic. It is listed as
  a limit.
- The "left open" metric was added in slice A.
- The guard for undated conflicts comes before slice A2.
- Malay questions are answered in Malay, with rules quoted in English as written,
  and a fixed Malay refusal sentence next to the English one.

## Dependencies checked

On 22 Dec 2026, `langgraph` 1.3.5 and `langgraph-checkpoint-postgres` 3.3.0
resolve together with the versions pinned in `pyproject.toml`, for Python 3.12
on Windows. Both are in `pyproject.toml` since B3. They bring in
`langchain-core` and `langsmith`, LangChain's hosted tracing client. The code turns
its tracing off, so no run data goes there.

The packages proposed for D1 also resolve with the pinned ones, for Python 3.12 on
Windows. PyPI lists no known vulnerability for those versions. They are in
`pyproject.toml` since D1a.
