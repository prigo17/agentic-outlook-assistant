# AI Outlook Assistant 

## 📘 Implementation status and architecture

> **Read [docs/IMPLEMENTATION_NOTES.md](docs/IMPLEMENTATION_NOTES.md)** for the architecture decisions, the deterministic/LLM boundary, trade-offs, known limitations, evidence, and the agentic workflow used to build this.

**Status.** Every endpoint, the React page and every test layer below are implemented and pass on the **mock provider**, which is the default and needs no credentials. The live BAML provider sits behind the same gateway and has passed two bounded manual Anthropic smoke tests, including one through the frontend, plus a five-case manual PromptFoo evaluation through the BAML gateway. Real-provider runs remain manual and opt-in (see [Real-provider runs](#real-provider-runs-manual-and-opt-in)).

**Architecture.**

```
React + TypeScript (Vite, :5173) ──HTTP/JSON, CORS──▶ FastAPI (:4000)
                                                        ├─ models.py      Pydantic request/response contracts
                                                        ├─ routes.py      thin HTTP adapters, one service call each
                                                        ├─ services/      NER, dates, validation, composition (deterministic)
                                                        │                 classifier, actions, reply (validate LLM output)
                                                        └─ services/llm/  LLMGateway protocol
                                                             ├─ mock.py          default, no network
                                                             └─ baml_gateway.py  live adapter, opt-in
```

**Layout.** `backend/` holds the FastAPI service, BAML prompts, pytest, PromptFoo and Postman/Newman. `frontend/` holds the React app, Vitest and Playwright. `docs/` holds the implementation notes.

---

## 🚀 Quick start (mock provider, two terminals)

Prerequisites: [uv](https://docs.astral.sh/uv/) (installs Python 3.12 for the backend) and Node.js.

**Terminal 1: backend**
```bash
cd backend
uv sync --python 3.12
LLM_PROVIDER=mock uv run uvicorn src.app.main:app --host 127.0.0.1 --port 4000
```

**Terminal 2: frontend**
```bash
cd frontend
npm ci
npm run dev
```

Open **http://localhost:5173**, paste an email (or use the sample in `frontend/tests/fixtures/sample.ts`), and click **Analyze email**. To check the API directly: `curl http://127.0.0.1:4000/healthz` returns `{"status":"ok"}`.

- `LLM_PROVIDER` defaults to `mock`. Setting it explicitly is recommended.
- The browser calls `http://localhost:4000` by default. If the page reports that it cannot reach the service, your system is probably resolving `localhost` to IPv6 while uvicorn listens on IPv4. Start Vite with `VITE_API_BASE_URL=http://127.0.0.1:4000 npm run dev`.

---

## ✅ Verification commands

Run from the directories shown. Every command below uses the mock provider and makes no paid calls.

```bash
# Backend: unit, integration and benchmark tests (453 tests)
cd backend && uv run pytest tests/unit tests/integration tests/benchmarks -q

# Backend: BAML prompt and type check
cd backend && uv run baml-cli check

# PromptFoo CI evaluation (mock gateway, 5 cases)
cd backend/promptfoo && npm ci && npm run eval:ci

# Newman functional and load. Needs the backend running with LLM_PROVIDER=mock on 127.0.0.1:4000.
cd backend/postman && npm ci && npm run newman:test   # 1 iteration, assert response shapes
cd backend/postman && npm run newman:load             # 50 iterations
```

```bash
# Frontend
cd frontend && npm ci
npm run lint
npm run build
npm run test:unit
npm run test:e2e           # Playwright, mocked API, Vite started by Playwright
npm run test:e2e:live      # Playwright, real FastAPI + Vite, mock provider, no interception
```

**One-time setup:** the Playwright suites need a browser. Run `cd frontend && npx playwright install chromium`.

**Live full-stack test.** `npm run test:e2e:live` starts the backend on `127.0.0.1:4000` with `LLM_PROVIDER=mock` and Vite on `127.0.0.1:5173` with `--strictPort`. It never reuses a server already on those ports, so stop any running dev server or backend first. The test pastes the sample email, analyzes it, regenerates a concise reply, and checks request counts. It runs on the mock provider and does not assert on generated prose.

**Mocked E2E.** `npm run test:e2e` intercepts every API call inside the browser, so it tests UI behaviour in isolation. Outside CI it may reuse a dev server already on port 5173.

### Why these test tools

- **Vitest** runs the frontend unit tests (domain rules and components). It uses the same Vite configuration as the app, so tests see the same transforms, and it pairs with jsdom and Testing Library for DOM assertions. The project already builds with Vite, so this adds no second toolchain.
- **Playwright** runs the browser tests in real Chromium. The mocked suite is deterministic because it intercepts the API. The live suite uses no interception, and Playwright's `webServer` option starts and stops both the FastAPI and Vite processes, so one command exercises the real HTTP and CORS path. Cypress would also satisfy the brief. Playwright was chosen for that multi-server, multi-origin setup.

### Real-provider runs (manual and opt-in)

Real-provider execution is **not part of any automated check**. On 9 and 10 November 2026 (Australia/Sydney), two bounded manual smoke tests sent synthetic emails through `POST /analyze` using Anthropic `claude-sonnet-5`: one direct API request and one request through the React frontend. Both returned schema-valid classifications, catalog-only entities, actions and replies. On 12 November 2026, the five synthetic PromptFoo cases were also run manually through the configured live BAML gateway: 5 of 5 passed, with no failures or errors, in 13 seconds at concurrency 1. These checks verify the live adapter, prompts and browser-to-provider path against a small rule-based evaluation set; they are not a broad quality, latency, reliability or cost evaluation.

To try it yourself, copy `backend/.env.example` to the ignored `backend/.env`, set `LLM_PROVIDER=baml`, `BAML_LLM_PROVIDER`, `BAML_LLM_MODEL` and `BAML_LLM_API_KEY` (and optionally `BAML_LLM_BASE_URL`), then start the backend with `uv run --env-file .env uvicorn src.app.main:app --host 127.0.0.1 --port 4000`. No `.env` file is committed. From `backend/`, a real-provider PromptFoo run can load that file with `node --env-file=.env promptfoo/scripts/run-eval.mjs real`. It makes paid calls and should run only with explicit approval. Keep keys out of the repository.

---

## ✅ Hard Requirements

1. **Backend:** **FastAPI (Python)**  
2. **Prompt management:** **BAML** (use it to define prompts, types, and LLM adapters)  
3. **LLM evaluation:** **PromptFoo** (add evals + CI-runnable config)  
4. **Frontend:** **Your choice**  
   - **React** (JS or TS) **or** **vanilla TypeScript** (no framework)  
5. **Testing (Python):** **pytest** for unit, integration, and simple **benchmark** tests  
6. **API functional + load testing:** **Postman** collection + **Newman** CLI scripts  
7. **UI testing:** **your choice** (e.g., Playwright, Cypress, Vitest+Testing Library, etc.) — justify in README

> You may mock the LLM locally if needed, but keep the BAML surface intact so we can swap providers.

---

## 🥅 Product Objective (MVP)

Build a single-page front end that accepts/pulls an email and, via your FastAPI service, returns:

1. **Classification** against a configurable **multi-label taxonomy**  
2. **Named-Entity Recognition (NER)** **restricted to a provided entity catalog** (no free-invented entities)  
3. **Action item extraction** (actor / action / when [ISO if present] / confidence)  
4. **Draft reply** with selectable **tone** (professional, friendly, concise, empathetic)

---

## 🔌 API Contracts (FastAPI)

### `POST /analyze`
Runs all four functions in one go.

**Request**
```json
{
  "emailText": "<raw email body>",
  "tone": "professional",
  "taxonomy": ["BILLING","BUG","FEATURE_REQUEST","SCHEDULING","SALES"],
  "entities": [
    {"id":"ACC-001","name":"Acme Corp","type":"Account"},
    {"id":"PROD-42","name":"SignalDesk","type":"Product"},
    {"id":"PERSON-7","name":"Jane Doe","type":"Person"}
  ]
}
```

**Response**
```json
{
  "classification": {
    "labels": ["FEATURE_REQUEST","SCHEDULING"],
    "scores": {"FEATURE_REQUEST":0.89,"SCHEDULING":0.62}
  },
  "entities": [
    {"match":"Acme","id":"ACC-001","type":"Account","start":15,"end":19}
  ],
  "actions": [
    {"actor":"Me","action":"Propose 30-min demo next week","when":"2025-09-25","confidence":0.82}
  ],
  "reply": {
    "tone":"professional",
    "text":"Hi Jane — Thanks for the request... (draft continues)"
  }
}
```

### `POST /classify`
```json
{ "emailText":"...", "taxonomy":[ "...", "..." ] }
```
→ `{ "labels":["..."], "scores":{"...":0.9} }`

### `POST /ner`
```json
{ "emailText":"...", "entities":[ {"id":"...","name":"...","type":"..."} ] }
```
→ `[ { "match":"Acme", "id":"ACC-001", "type":"Account", "start":15, "end":19 } ]`

### `POST /actions`
```json
{ "emailText":"..." }
```
→ `[ { "actor":"...", "action":"...", "when":"yyyy-mm-dd|null", "confidence":0.0-1.0 } ]`

### `POST /reply/suggest`
```json
{ "emailText":"...", "tone":"concise|friendly|professional|empathetic", "hints":["bullet points ok"] }
```
→ `{ "text":"..." }`

---

## 🧩 BAML (Prompt & Type Management)

- Prompts and types: `backend/baml_src/`.
- Generated client: `backend/src/app/baml_client/`. Provider adapter: `backend/src/app/services/llm/baml_gateway.py`.
- Keep prompts **grounded** (few-shot optional). Use BAML types so outputs validate against Pydantic models.

---

## 📏 LLM Evals with PromptFoo

- Add a `promptfooconfig.yaml` referencing:
  - datasets (`/promptfoo/datasets/emails.yaml`)
  - golden/expected outputs or heuristics (e.g., must include certain labels if present)
  - provider config (local mock OK)  
- Include commands to run eval locally and CI-friendly (headless) mode.  
- Provide at least **3 test cases** covering:
  - simple scheduling + sales,
  - multi-entity detection,
  - action extraction with relative dates.

---

## 🖥️ Frontend (Your Choice)

- **Option A:** React (JS/TS) + Vite (recommended)  
- **Option B:** Vanilla TypeScript + minimal bundler (esbuild/tsup)  
- Build a single page with:
  - **Email input** (textarea or file upload `.txt/.eml`)  
  - **Analyze** button  
  - **Results**:  
    - Tags (chips with confidence on hover)  
    - Entities (table: name, type, id, snippet)  
    - Actions (table: actor, action, when, confidence)  
    - Draft reply (readonly) + Tone dropdown + Regenerate + Copy  
  - **Config**: upload/replace taxonomy & entities at runtime

**UI Testing:** choose Playwright/Cypress/etc. Briefly justify choice in README (see [Why these test tools](#why-these-test-tools)).

---

## 🧪 Testing Requirements

### Python (pytest)
- **Unit tests:** services (classifier, ner, actions) with BAML mocked if needed  
- **Integration tests:** FastAPI routes (TestClient) happy paths + error paths  
- **Benchmarks:** simple timing thresholds (e.g., `/analyze` under X ms for sample data). You can use `pytest-benchmark` or custom timers.

### API Functional & Load (Postman + Newman)
- Provide a **Postman collection** targeting `localhost` with:
  - `/classify`, `/ner`, `/actions`, `/analyze` happy-path requests
  - Environment vars (base URL)  
- Provide **Newman** scripts:
  - `npm run newman:test` — functional suite (assert response shapes)  
  - `npm run newman:load` — simple load (e.g., 50–100 iterations)

### UI Tests (Your Choice)
- At least **1–2 happy-path** tests: load page → paste email → run analyze → assert key DOM nodes present.

---

## 🔒 Security & Privacy (Prototype)

- Keep secrets in `.env`; **don’t commit them**.  
- Process email bodies **in memory**; do not persist.  
- If you log, redact content (or avoid logging raw text).  
- Validate all inputs (Pydantic models); set CORS appropriately for local dev.

---
