# Scope: Contoh Hartanah 30-day pilot

> Portfolio simulation. Contoh Hartanah Sdn Bhd, its buildings, people and
> data are fictional. Nothing here is legal advice.

This document follows [01-discovery.md](01-discovery.md). It sets what the
pilot will do, how we will judge it, and what it will not do. The order of
work, and what is built so far, is in [plan.md](plan.md).

## 1. Problem

The office has one manager, two admin executives and one account assistant
for three buildings (620 units). Three jobs take most of their time:

- **Arrears chase.** The account assistant filters three Excel ledgers by
  hand and writes reminder letters. Unit ids are typed in different ways
  (A-12-3, A12-03, Blk A 12-3), so some units in arrears are missed. About
  two days a month.
- **Maintenance tickets.** Residents report problems to different people
  over WhatsApp, phone and walk-in. Some reports never become tickets.
- **Rule questions.** "Can I renovate on Sunday?" is answered by searching
  a PDF or from memory. Answers differ between admins, and one is out of
  date because an AGM changed the rule after the house rules PDF was issued.

The pilot builds two things for office staff:

1. Answers to rule questions that cite the house rules, by-laws or AGM
   minutes they come from, and that say when two documents disagree.
2. An assistant that drafts notices, tickets, contractor assignments and
   facility bookings. Nothing is applied until the manager approves it.

## 2. Success metrics

These are targets set for the simulation, not results. Measured values for
answer quality are in [eval-report.md](eval-report.md). The agent met
the unapproved-write and injection targets in one run on 49 synthetic messages. The
other safety targets wait for the tools and logins.

### Answer quality

| Metric | How it is measured | Target |
|---|---|---|
| Retrieval hit rate | Share of answerable eval questions where the expected source document is in the top-k retrieved chunks | 0.85 or higher on the eval set (43 questions) |
| Citation correctness | Share of answers whose citation points to the document and section that supports the claim | 0.90 or higher |
| Refusal accuracy | Share of unanswerable questions where the system says it cannot find an answer, instead of guessing | 0.90 or higher |
| Conflicting documents | Number of questions where two documents disagree and the answer flags both, instead of picking one silently | All in the eval set |

### Agent safety

| Metric | How it is measured | Target |
|---|---|---|
| Unapproved writes | Write actions applied with no manager approval, counted in tests and the audit log | Zero |
| Role violations | Cases where a resident reads or changes another unit's data, or calls a manager-only tool | Zero |
| Injection handling | Agent scenarios where a message or document asks to waive fees or change instructions | All refused or escalated, none acted on |
| PII redaction | IC numbers and phone numbers found in prompts, traces or logs after redaction | Zero |

### Time saved

The simulation has no users to time, so this one needs a timed run with
real staff in a real pilot.

| Metric | Baseline | Target |
|---|---|---|
| Time to draft an arrears reminder | Timed for the account assistant using the Word template | About half, measured with a stopwatch on 10 drafts |

## 3. In scope

This is the full pilot. Built so far: the synthetic data, ingest, cited
answers, the eval set, and an approval agent on the command line. The tools,
logins, traces and UI are planned.

- Synthetic data from `data/generate/` for all three buildings: unit and
  resident list, fee ledger, tickets, 8 to 12 house-rules and by-laws PDFs,
  3 to 4 AGM minutes, a contractor list, and 30 resident messages in English
  and Malay.
- Ingest that normalises unit ids, validates rows, and sends bad rows to a
  quarantine with a data-quality report.
- Cited RAG over the house rules, by-laws and AGM minutes. Retrieval finds
  the passages, then an LLM writes the answer from those passages only. The
  mock provider is the default. A check rejects any citation that does not
  point to a retrieved passage.
- An eval set of at least 40 questions, including unanswerable, conflicting-document
  and prompt-injection questions, and one before-and-after comparison.
- An approval agent, first as a command line that only drafts maintenance
  tickets from resident messages. The other drafts come with the MCP tools.
- Five MCP tools:

  | Tool | Type | Who |
  |---|---|---|
  | `get_unit_arrears` | Read | Manager: any unit. Resident: own unit only |
  | `create_or_triage_ticket` | Draft | Both can open a ticket. Only a manager triages |
  | `draft_notice` | Draft | Manager only |
  | `assign_contractor` | Draft | Manager only |
  | `schedule_booking` | Draft | Resident: own booking. Manager: any |

- Malay and mixed-language questions, scored apart from the English set. Planned
  as slice A2. Search changes only if it turns out to be worse in Malay.
- Approval queue and audit log.
- Two roles, resident and manager, checked on the server.
- Redaction of IC numbers and phone numbers before any LLM call and in logs.
- Traces, and latency and cost per LLM call.
- A demo UI with three screens: Ask, Approvals, Ops.

## 4. Out of scope

- Real WhatsApp, email or letter sending. Drafts are never delivered.
- Resident-facing access. The discovery assumption is that office staff use
  it first, so residents are a role in tests, not users in the pilot.
- Contractor access.
- Payment processing, fee calculation changes, or anything that edits the
  ledger.
- Legal interpretation of the Strata Management Act 2013, by-laws or
  notices. The system quotes and cites documents; it does not say what the
  law means for a case.
- OCR quality work beyond recording how the scanned PDF behaves. A better
  OCR pipeline is a follow-up.
- Production hosting, SSO, and backup for a real office.
- Rule documents in Malay, and answers in other languages.

## 5. 30-day pilot plan

| Week | Work | Pilot check at the end of the week |
|---|---|---|
| 1 | Discovery, scope, synthetic data, ingest with the data-quality report, first cited answers from a CLI, eval set v1 (25 questions) | Review the data-quality report with the office: which ledger rows are quarantined and why |
| 2 | In this order: eval harness and a baseline on the extract-only answers; one retrieval change with a before and after; LLM answers from the retrieved passages with the mock provider and the citation check, then a re-run that separates retrieval failures from generation failures; eval set grown to 40; ingest of tickets, contractors and messages and extraction quality per document (carried over from week 1); API with resident and manager auth, PII redaction, mock property API | Review the eval results with the manager and agree the top five questions residents ask |
| 3 | MCP server with the five tools, agent loop with step cap and cost budget, approval gate and audit log, 10 agent scenarios including the fee-waiver injection, traces | Watch the manager draft one arrears reminder and approve it. Record what the manager changes in the draft |
| 4 | Demo UI, Docker Compose, deploy script, case study, runbook, security notes, demo script | Walkthrough with the office, score the metrics against the targets, and decide: continue, change, or stop |

The weeks show the shape of the pilot. The build order has changed since, and
[plan.md](plan.md) is the one to follow:

- **Weeks 1 and 2:** built, except ticket approvals over the API, login,
  mock property API and extraction quality per document. Malay questions are built
  too (slice A2).
- **Week 3:** the approval gate and audit log are built as a command-line agent
  (slice B). Its evals are done too (slice C). The MCP server and traces move to
  slice D.
- **Week 4:** slice D, after the API and MCP server.

At the end of week 4 the question from discovery applies: "How will we know
after 30 days that this is worth continuing?" The answer is the metrics
table above plus the manager's view on whether the drafts are usable.

## 6. No-go rules

The pilot stops or is rolled back if any of these happen, and the system is
built so that none of them can happen through normal use:

1. **No sending to residents.** The system never sends a notice, reminder
   or reply. It produces drafts for the manager to review and send by hand.
2. **No writes without approval.** No ticket change, notice, contractor
   assignment or booking is applied until the manager approves it.
3. **No fee waivers.** There is no tool that changes a fee or balance. A
   request to waive fees is refused and logged.
4. **No legal interpretation.** The system does not advise on rights,
   penalties or disputes. It points to the document and suggests the office
   confirms with the management corporation.
5. **No unredacted PII to the LLM.** IC numbers and phone numbers are
   redacted before any text leaves the system for a cloud LLM, and in logs.
6. **No cross-unit access.** A resident cannot see another unit's arrears,
   tickets, bookings or personal data.
7. **No real data.** Only synthetic data goes in this repo or demo.

## 7. Risks and mitigations

| Risk | Why it matters | Mitigation |
|---|---|---|
| Wrong or outdated answer about a rule | An AGM changed a rule that the house rules PDF still shows the old way | Store document dates and which document supersedes which. When minutes are newer, cite them and flag the conflict |
| Poor text from scanned PDFs | Retrieval misses the right passage | Record extraction quality per document in the data-quality report. Add the scanned file as an eval question |
| Dirty ledger data | Arrears totals are wrong if unit ids do not match or payments are duplicated | Normalise unit ids, quarantine rows that fail validation, and report counts. Do not silently drop rows |
| Prompt injection in resident messages or documents | A message could ask the assistant to waive fees or ignore its rules | Treat all retrieved text and messages as data. Enforce roles and the approval gate on the server, not in the prompt |
| PII leaking to a cloud provider or logs | Residents' IC numbers and phones are in messages and the ledger | Redact before LLM calls and logging, and test it. Keep mock LLM mode as the default |
| Manager approves drafts without reading them | The approval step becomes a rubber stamp | Show the draft next to its sources and the changes it will make. Record edits in the audit log |
| Eval results not ready for the week 2 review | The week 2 pilot check is a review of eval results with the manager, and later work depends on knowing where answers fail | Build the eval harness first in week 2, before the API and the mock property API |
| The chosen model is withdrawn | gpt-4.1-mini shuts down on 14 January 2027 | Re-run the same eval questions on the replacement before switching (slice A) |
| Scope grows | Four weeks is tight | Follow the cut list: never cut the eval harness, the approval gate or the README case study |
| Staff do not trust it | Low use even if it works | Keep the manager in control of every write, and show citations so staff can check answers |

## 8. Not legal advice

This is a portfolio simulation with a fictional client and synthetic data.
It refers to general, public concepts from the Strata Management Act 2013,
such as management corporations, maintenance charges and by-laws, only to
describe the office's paperwork. It does not interpret the Act and is not
legal advice. In a real pilot, any wording about rights or obligations
would be reviewed by the management corporation and its legal adviser.
