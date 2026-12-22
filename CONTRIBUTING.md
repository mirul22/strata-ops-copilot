# Contributing

Thanks for taking a look. This is a portfolio project that I maintain alone, so
please open an issue before you write code. Only I can push or merge to `main`.
Everyone else works from a fork.

## How it works

1. **Open an issue.** Use the
   [bug or change form](https://github.com/mirul22/strata-ops-copilot/issues/new/choose).
   Check first that nobody has reported it already.
2. **Wait for my reply.** I'll say whether it fits the project, so you don't
   spend time on something I can't merge.
3. **Fork the repo** and make a branch in your fork, such as
   `fix/quarantine-reason`.
4. **Make the change.** Keep it to what the issue asks for.
5. **Open a pull request** to `main`. Put `Closes #12` in it, with your issue's
   number.
6. **I review it.** I may ask for changes. When it's ready, I merge it.

A pull request without an agreed issue may be closed until there is one.

## Set up

You need Python 3.12. You don't need an API key, Docker or a database for the
checks. Without a database the `agent` tests are skipped, and the
[README](README.md#run-it) says how to run them. From the root of your fork, on Windows:

```
python -m venv .venv
.venv\Scripts\activate
python -m pip install --upgrade pip
python -m pip install -e . --group dev
```

On Mac or Linux, activate with `source .venv/bin/activate` instead. To run the
project itself, see the [README](README.md#run-it).

Run these before you open the pull request:

```
ruff format --check .
ruff check .
mypy conftest.py data ingest rag eval agent services
pytest
```

## Rules for changes

- Never add real personal data. All names, IC numbers, phone numbers and
  addresses must be synthetic and come from `data/generate/`.
- Never commit `.env`, keys or passwords.
- Tests must not call a real LLM.
- Add or update a test when behaviour changes.
- Ask in the issue before adding a dependency.
- Don't write anything that reads as legal advice.

Commit messages look like this:

```
fix(ingest): quarantine ledger rows with unknown unit ids
```

By contributing, you agree that your work is released under the
[MIT License](LICENSE).
