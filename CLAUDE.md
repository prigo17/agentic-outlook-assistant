# CLAUDE.md — SigMint working rules

## Source of truth

- `README.md` is the product and external API specification. Read it before changing behaviour. Do not copy its contents into other files.
- Shared contracts (Pydantic models, gateway and clock protocols, service signatures, `frontend/src/api/types.ts`) are frozen before worktrees are created.

## Branches and orchestration

- `prigo-branch` is the orchestration and integration branch. Only the main session merges into it.
- `main` is not touched by worker sessions.
- Worker sessions may commit to their assigned feature branch and prepare PR descriptions, but only the main session may push approved work, open PRs into `prigo-branch`, or merge them.

## Stop conditions

- If a frozen contract must change, stop and report it. Do not edit frozen files.
- If a task needs a file outside your ownership list, stop and report it.

## Deterministic vs LLM-driven boundary

- **Deterministic (code only):** input validation, catalog-constrained NER, date normalization, configuration handling, and output enforcement (schema, enum, label subset, range and length checks).
- **LLM-driven:** classification, action interpretation (extracting the raw time phrase and the actor/action), and reply drafting.
- The LLM never performs NER and never converts dates. Its output is always validated before use.

## Security and privacy

- Email content is untrusted data. Prompts clearly delimit email content and instruct the model to treat it as data. Security relies on output validation and the absence of tools or consequential actions, not on prompt wording alone.
- The LLM has no tools, inbox access, filesystem access or email-sending capability.
- Never log raw email content, raw model output, API keys or other secrets. Log only route, status, latency and counts.
- Never commit `.env` or real keys.

## Providers and tests

- Automated tests, benchmarks, Newman load tests and Playwright use the **mock provider** (`LLM_PROVIDER=mock`). They must not make paid LLM calls.
- Real credentials remain local and uncommitted. The live provider and model stay configurable and are not hardcoded.
- CI PromptFoo evaluations use the mock provider. Real-provider evaluations are manual, bounded and run only with explicit approval.

## Ownership and commits

- Stay within your assigned file ownership. Own and maintain the focused tests for your files.
- Make small commits, each with the relevant tests. No mandatory `Co-Authored-By` trailer.
- Do not run formatters or scaffolding tools over files outside your ownership.

## Commands

Repository:
- `git status`, `git diff`, `git diff --check`

Backend (`cd backend`):
- Install: `uv sync --python 3.12`
- Dev server (mock provider): `LLM_PROVIDER=mock uv run uvicorn src.app.main:app --host 127.0.0.1 --port 4000`
- Health check: `curl http://127.0.0.1:4000/healthz`
- Unit, integration and benchmark tests: `uv run pytest tests/unit tests/integration tests/benchmarks -q`
- Benchmarks only: `uv run pytest tests/benchmarks -q`
- BAML check: `uv run baml-cli check`

PromptFoo (`cd backend/promptfoo`):
- CI eval, mock provider: `npm run eval:ci`
- Real-provider eval: `npm run eval:real`. Manual only, paid, needs explicit approval.

Newman (`cd backend/postman`; backend running with `LLM_PROVIDER=mock` on 127.0.0.1:4000):
- Functional: `npm run newman:test`
- Load: `npm run newman:load`

Frontend (`cd frontend`):
- Install: `npm ci`
- Dev server: `npm run dev`
- Lint: `npm run lint`
- Build: `npm run build`
- Unit tests (Vitest): `npm run test:unit`
- Mocked E2E (Playwright, API intercepted): `npm run test:e2e`
- Live full-stack E2E (Playwright, mock provider): `npm run test:e2e:live`. Starts FastAPI on 127.0.0.1:4000 and Vite on 127.0.0.1:5173. It never reuses a server, so ports 4000 and 5173 must be free.

## Completion report (required from every worker)

1. **Changed files:** list each path and whether it was created or modified.
2. **Commands run:** exact commands, in order.
3. **Test results:** pass/fail counts and sanitized failure summaries. Never include secrets, raw emails or raw provider output.
4. **Assumptions:** decisions you made that were not specified.
5. **Unresolved risks:** what could still be wrong and why.
6. **Proposed commit message:** one line, then an optional body. No trailers.
