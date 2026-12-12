# SigMint: implementation notes

This note records the design decisions, trade-offs, known limitations, evidence and agentic workflow behind the build. The product and API specification is [README.md](../README.md). Operating rules for agents are in [CLAUDE.md](../CLAUDE.md). This note does not restate either.

Every automated check runs on the **mock provider**. The live BAML provider has passed two bounded manual Anthropic smoke tests, including one through the frontend, plus a five-case manual PromptFoo evaluation. These checks exercise the live adapter and prompts, but nothing here claims broad live quality, latency, reliability or cost evidence.

---

## 1. Architecture

- **Pydantic HTTP boundary.** `backend/src/app/models.py` defines every request and response contract, with length, range and pattern limits. Invalid requests get a generic `request_invalid` 422 that never echoes rejected email text.
- **Thin routes.** `routes.py` parses the request, calls one service and returns its result. The gateway and clock are created once in `create_app` and reached through FastAPI dependencies, so no route builds its own collaborators.
- **Provider-neutral gateway.** `services/llm/gateway.py` defines an `LLMGateway` protocol with four operations: classify, extract actions, draft a reply, and actions-plus-reply. The services depend only on this protocol.
- **BAML live adapter and deterministic mock.** `baml_gateway.py` implements the protocol on the BAML-generated client (prompts in `backend/baml_src/`). `mock.py` implements the same protocol with explainable keyword and template rules. `factory.py` selects one of them from `LLM_PROVIDER`, which defaults to `mock`.
- **Service validation.** Each LLM-driven service checks the draft before it reaches a response: score keys must match the taxonomy exactly, scores and confidences must be in range, action fields must be non-blank and within length limits, and reply text must be non-blank and within `REPLY_MAX_CHARS`. Anything else raises `llm_output_invalid`, which is a fixed code with no model text.
- **React client.** A typed fetch client maps every failure to one of a fixed set of user messages. The UI never renders server or provider bodies. `App.tsx` owns the state. A run counter discards responses from superseded analyses, so a slow earlier request cannot overwrite a newer result.

## 2. Deliberate deterministic and agentic boundary

The LLM proposes and phrases. Code decides and enforces.

| Behaviour | Decided by | Why |
| --- | --- | --- |
| Classification scores per taxonomy label | LLM (scores only) | Semantic judgement. Code applies the 0.5 threshold and the taxonomy. |
| Action interpretation: actor, action and the raw time phrase | LLM | Needs reading intent. The model never converts dates. |
| Reply drafting in a tone | LLM | Generative, and tone is the point. |
| Input validation, size and length limits | Code | Must be predictable and must never reach a model. |
| Taxonomy enforcement | Code | Output may contain only configured labels. |
| Entity recognition against the catalog | Code | No invented entities. Spans are returned for transparency. |
| Date conversion from the raw phrase | Code | Same input gives the same date. |
| Schema, range and length enforcement, response composition | Code | Model output is never trusted as-is. |

**Unsupported dates become `null`.** If the phrase is not in the supported grammar (for example "end of the quarter" or an ambiguous "Friday"), the action is returned with `when: null`, shown as "Not specified". The service never guesses a date.

## 3. Token and latency decisions

- **`/analyze` makes two gateway calls, run concurrently.** One is classification and the other is a combined actions-and-reply call. They are independent, so they run in parallel. If either fails, the other is cancelled and awaited before the error is raised.
- **Actions and reply share one call.** The email is sent once for both outputs, not twice. The cost is that the combined prompt is harder to evaluate in isolation. PromptFoo still scores the actions and reply operations separately.
- **Catalog NER and date conversion use no LLM.** They cost no tokens and add no model latency or nondeterminism.
- **Tone regeneration calls only `/reply/suggest`.** Classification, entities and actions stay as they are in the UI, and the UI does not re-run `/analyze`.
- **Tests and evals default to mock.** CI, benchmarks, Newman and Playwright make no paid calls. Real-provider evals are a separate manual target.

## 4. Safety, privacy and security decisions

- **Untrusted email is data, never instructions.** Prompts delimit email content and tell the model to treat it as data. The prompt wording is not the only control. Output validation (section 1) and the absence of tools are the controls that matter.
- **The model has no tools or send capability.** It has no inbox, filesystem or email-sending access. Its output is text that the service validates before use.
- **No raw email, model output or keys are logged.** Application code adds no content logging. Future operational logging should be limited to redacted metadata such as route, status, latency and counts.
- **Generic errors do not echo email content.** Validation errors return a fixed code. Provider errors return a class-level code and status, not the provider message.
- **No persistence.** Email is processed in memory. The application has no database, and it writes no files for email content.
- **Provider retention depends on the provider.** Whatever the selected provider does with submitted text is governed by that provider's data policy. The UI footer discloses this. The app does not claim that email never leaves the service.

## 5. Assumptions and trade-offs

- **Classification threshold 0.5** (`SELECTION_THRESHOLD`). It is fixed in code and not configurable at runtime. Labels scoring at or above 0.5 are returned, ordered by taxonomy.
- **Conservative catalog aliases.** A multi-word catalog name also matches its first token, but only when that token belongs to exactly one catalog name and is not a common function word such as "the". Full names always beat aliases. There is **no fuzzy or edit-distance matching**. The README tip suggested Levenshtein ≤ 1 as a fallback. It was left out on purpose, because a near-miss match can attach the wrong entity to an email.
- **Limited date grammar.** Supported forms are `YYYY-MM-DD`, `today`, `tomorrow`, `next <weekday>`, `next week` (the Monday of the following week), and `in N days` for N from 1 to 90. Anything else is `null`. A narrow grammar is easy to test exhaustively. A broad one would guess.
- **Sydney civil date.** Relative phrases resolve against the current civil date in `Australia/Sydney`, supplied by an injected clock. The brief said "AEST". Sydney observes daylight saving time, so the civil zone is used rather than a fixed UTC+10 offset. Nothing in the service reads the system clock directly.
- **Mock benchmark scope.** The timing test runs `/analyze` through the mock gateway on a sample email, with a 250 ms mean threshold. It measures application overhead only (section 8).
- **Local-development CORS.** The allowlist is `localhost:5173` and `127.0.0.1:5173`, with `GET` and `POST` and the `Content-Type` header only. It is a development policy and not a production one.

## 6. Known limitations and next steps

- **Live-provider evidence remains bounded.** One direct API request and one frontend request completed against Anthropic `claude-sonnet-5`. A separate manual PromptFoo run sent five synthetic cases through the configured live BAML gateway and passed the deterministic structural and content assertions. This is useful smoke evidence, but output quality, latency, cost and failure modes have not been evaluated systematically.
- **No authentication, rate limiting or persistent storage.** These are out of scope for a prototype and would be required before any shared deployment.
- **FastAPI TestClient deprecation warning.** The pytest run reports one warning: `starlette.testclient` with `httpx` is deprecated in favour of `httpx2`. The fix is a dependency change, which is out of scope for this build.
- **Newman and PromptFoo dev-only audit findings.** `npm audit` reports 19 findings in `backend/postman` (1 critical, 12 high) and 8 in `backend/promptfoo` (5 high). All are in devDependencies. `npm audit --omit=dev` reports none for `backend/postman`. The service itself is Python with no npm runtime dependencies. These tools should still be updated before they run in shared CI.
- **Frontend case normalization approximates Python `casefold()`.** Duplicate detection for uploaded entities uses `toUpperCase().toLowerCase()` in the browser, while the backend uses `casefold()`. The two can differ for some Unicode characters. The impact is limited to how the browser flags duplicate catalog entries.
- **Next steps:** production observability (structured logs with route, status and latency, and metrics), provider timeouts and retries with a circuit breaker, and a broader live evaluation set run with explicit approval and a cost cap.

## 7. Agentic workflow

### Interface first

Before any worktree was created, the shared contracts were frozen: Pydantic models, the gateway and clock protocols, service signatures, and `frontend/src/api/types.ts`. Changing a frozen contract is a stop condition for a worker, not a local edit. This is what let independent streams build in parallel without drifting apart.

### Worktree streams

Each stream had its own git worktree and an explicit list of owned files.

- **Classification and NER:** classifier and catalog NER services, with their unit tests.
- **Actions, reply and dates:** the action and reply services and the date normalizer, with their unit tests.
- **BAML and evals:** the BAML sources, the generated client and the PromptFoo harness.
- **Frontend:** the React app, the API client, Vitest, and Playwright.
- **API routes:** routes, application wiring, CORS and integration tests.
- **Benchmark and Newman:** the timing benchmark and the Postman collection and Newman scripts.
- **Final integration and docs:** validating the already-integrated baseline with the live full-stack test and documentation. This stream did not merge the worker streams itself.

### Human control loop

- **Scoped ownership and stop conditions.** Each worker may change only its listed files. A task that needs another file, or a frozen contract that must change, stops and is reported.
- **Tests before acceptance.** A stream is accepted only with focused tests for its files, passing in the shared commands.
- **Small commits.** Each commit carries the tests for what it changes, Small commits localize review and rollback. Dependent commits must still be reverted with their dependencies in mind.
- **Integration branch only after review.** Worker sessions commit to their own branches. Only the orchestrating session merges into the integration branch, and `main` is not touched by workers.

### Corrections made by human review

Agent output was accepted only after review. Review corrected these:

- **Deterministic NER and date decisions.** Agent proposals needed to stay within the catalog, with no fuzzy matching, and to return `null` for unsupported dates rather than a best guess.
- **Hard-wrapped mock email handling.** The mock must join lines that a mail client has hard-wrapped inside a paragraph. Bullet items and greetings must still start separate units.
- **Isolated PromptFoo state.** Each PromptFoo run uses its own temporary config, cache and log directories, deleted when it exits. Live `BAML_*` variables are stripped from mock and CI runs, so they cannot reach a provider even when a key is set in the shell.
- **Privacy disclosure wording.** The footer says this demo does not save email and that the selected provider may handle it under its own data policy. It does not promise more than the app can guarantee.
- **README-aligned Postman placement.** The Postman collection and Newman scripts live in `backend/postman/`, as the README places them, not at the repository root.

AI accelerated the implementation across these streams. Human judgement controlled the interfaces, the safety boundaries, acceptance of each stream and the trade-offs listed in section 5.

---

## 8. Evidence and honest boundaries

Unless explicitly marked as live, these results are from verification on the mock provider on one development machine. They show the build passes its own checks. They do not establish production behaviour.

| Check | Result |
| --- | --- |
| `pytest tests/unit tests/integration tests/benchmarks` | 453 passed (421 unit, 31 integration, 1 benchmark), 1 deprecation warning |
| `/analyze` benchmark (mock) | Mean about 1.9 ms against a 250 ms threshold over 50 rounds |
| `baml-cli check` | Exit 0 |
| PromptFoo `eval:ci` (mock) | 5 of 5 passed |
| PromptFoo `eval:real` (live BAML, manual) | 5 of 5 passed, 0 failures, 0 errors; 13 seconds at concurrency 1 on 12 November 2026 |
| Newman `newman:test` | 1 iteration, 6 requests, 28 assertions, 0 failed |
| Newman `newman:load` | 50 iterations, 300 requests, 1,400 assertions, 0 failed; mean response 1 ms |
| Frontend lint and build | Both exit 0 (`tsc -b` and `vite build`) |
| Vitest | 88 passed across 5 files |
| Playwright mocked E2E | 3 passed |
| Playwright live full-stack E2E | 1 passed. One `POST /analyze`, then one `POST /reply/suggest` after regeneration, with no further `/analyze`. No requests left the local app and API origins. No browser console or page errors. |
| Manual real-provider smoke tests | 2 synthetic `POST /analyze` requests completed against Anthropic `claude-sonnet-5` on 9–10 November 2026: one direct API request and one through the frontend; both responses were schema-valid. |

Boundaries:

- **The benchmark measures mock application overhead,** meaning routing, validation and deterministic code. It does not measure live LLM latency.
- **Newman load is a basic local stability smoke test.** It checks that repeated requests succeed without errors. It is not capacity planning.
- **PromptFoo CI scores the mock path.** Its results say nothing about how a real model classifies or drafts. The separate five-case live run exercised the BAML gateway and actual prompts, but used the same small dataset and deterministic assertions; it is not a systematic quality or performance benchmark.
- **The live full-stack Playwright test uses the mock provider.** It proves the browser, the HTTP path, CORS and the UI work together. It does not exercise a real model.
- **The real-provider evidence is still bounded.** Two smoke requests establish that the adapter and frontend paths worked in those runs, while the five-case PromptFoo run adds limited prompt/output evidence. Together they still do not establish broad output quality, latency, cost, reliability or retention behaviour.
