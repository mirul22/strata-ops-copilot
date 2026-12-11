# strata-ops-copilot

Portfolio project: a simulated forward-deployed engagement for a fictional
Malaysian property management office, Contoh Hartanah Sdn Bhd. All data is
synthetic. Not legal advice.

Cited answers over house rules and AGM minutes, plus an agent that drafts
notices, triages tickets and schedules bookings, with human approval on
every write.

Status: in progress.

## Development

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
```

Checks:

```
ruff format --check .
ruff check .
mypy data ingest rag
pytest
```