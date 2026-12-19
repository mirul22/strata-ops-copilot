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
No, you cannot renovate on Sunday at Residensi Meranti. According to the AGM
minutes dated 2025-06-14, with effect from 1 July 2025, no renovation works
are allowed on Sundays and public holidays [1]. This update overrides the
previous house rules which allowed renovation on Sundays from 10:00 am to
4:00 pm [2].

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
run, on gpt-4.1-mini:

| Check | Result |
|---|---|
| Right document cited anywhere in the answer | 35 of 36 |
| Right source cited first | 32 of 36 |
| Refused when the documents have no answer | 6 of 7 |
| Conflicting rules flagged, newer one first | 3 of 5 |

In the two conflicts that fail, the answer shows both rules but leads with an
undated document. [docs/eval-report.md](docs/eval-report.md) has all 11 runs,
what failed and why.

## What works today

- **Cited answers** (`rag/`): search with Postgres and pgvector, then an
  answer from extracts or an LLM. An LLM answer is rejected if it cites a
  passage it wasn't given, and replaced with a refusal if it repeats the
  system prompt.
- **Data import** (`ingest/`): cleans the office's messy ledgers, unit numbers,
  contractors, tickets and messages. Bad rows go to a quarantine file with the
  reason, and IC and phone numbers are removed from messages.
- **Evals** (`eval/`): 43 questions scored by code, with every run saved.

## Not built yet

An agent that drafts notices, sorts tickets and schedules bookings, with the
manager approving every change. The plan is in
[docs/architecture.md](docs/architecture.md) and
[docs/security.md](docs/security.md).

## Run it

Python 3.12. From the repo root:

```
python -m venv .venv
.venv\Scripts\activate
python -m pip install --upgrade pip
python -m pip install --group dev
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

Checks:

```
ruff format --check .
ruff check .
mypy data ingest rag eval
pytest
```
