---
name: quality-gate
description: Use after making a code change and before saying it is done.
---
# Quality gate

Run every check that applies to the changed files and fix failures before
reporting back.

Python:
- `ruff format --check .`
- `ruff check .`
- `mypy --strict services/api eval data`
- `pytest -q`

TypeScript:
- `npx tsc --noEmit`
- `npx eslint .`
- `npx prettier --check .`

Then review the diff against these questions:
- Does every line serve the request? Remove anything that does not.
- Any comment that only repeats the code? Delete it.
- Any unused import, dead code, TODO or placeholder? Remove it.
- Any secret, real-looking personal data, or unredacted IC or phone? Fix it.
- Any role check done only in the UI or prompt? Move it to the server.
- Does a test cover the new behaviour and one failure case?
- Does it run with `LLM_PROVIDER=mock`?

Report: which checks ran, their result, and anything you could not fix.
Do not commit.
