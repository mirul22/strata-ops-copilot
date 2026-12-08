---
name: commit-message
description: Use when a change is ready, to suggest a commit message for the owner to use.
---
# Commit message

Suggest one message in Conventional Commits style. Never run git commit.

Format:

    <type>(<scope>): <short summary in imperative mood, under 60 chars>

    <optional body: why the change was made, wrapped at 72 chars>

- Types: feat, fix, refactor, test, docs, chore, ci.
- Scopes: ingest, rag, eval, api, agent, guardrails, mcp, pms, web, deploy,
  docs, data.
- Summary says what changed, not how. No trailing period.
- No emoji, no Co-authored-by, no mention of AI or Cursor.

Examples:

    feat(ingest): quarantine ledger rows with unknown unit ids
    test(guardrails): cover fee-waiver request from resident role
    docs(scope): add no-go rules for the 30-day pilot
