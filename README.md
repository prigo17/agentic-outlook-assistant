# SigMint

SigMint is a standalone AI email assistant built with React, TypeScript, and FastAPI. Paste an email or upload a `.txt` or `.eml` file to analyze it and draft a reply. Open messages and send replies in your mail client.

- **Classify an email** against a configurable taxonomy. An email can receive several labels, and each label gets a score.
- **Find catalog entities** and see where they appear in the email. Matching runs locally in the backend against the supplied catalog.
- **Extract action items** with an actor, an action, a confidence score, and a date when the app can resolve one. Relative dates use the current date in Sydney.
- **Draft a reply** in a professional, friendly, concise, or empathetic tone. Change the tone to regenerate the draft, then copy it to your mail client.

## Run locally

Install Node.js with npm (24.15 or later on the 24.x line, or 26 or later). For Python 3.12, install [uv](https://docs.astral.sh/uv/).

In one terminal, start the FastAPI backend from the repository root. The default mock provider uses rules and templates and needs no API key.

```bash
cd backend
uv sync --locked --python 3.12
LLM_PROVIDER=mock uv run uvicorn src.app.main:app --host 127.0.0.1 --port 4000
```

In a second terminal, start the React frontend from the repository root.

```bash
cd frontend
npm ci
VITE_API_BASE_URL=http://127.0.0.1:4000 npm run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

Open <http://127.0.0.1:5173>. Paste an email or upload a file, select a tone, and click **Analyze email**. The [sample email](frontend/tests/fixtures/sample.ts) works with the built-in taxonomy and catalog. Uploaded `.eml` files are read as raw text. The email input accepts up to 20,000 characters.

Under **Configuration**, upload a taxonomy as a JSON array of labels or a text file with one label per line. Labels must be unique and use uppercase letters, digits, and underscores, starting with a letter. Upload an entity catalog as a CSV with the headers `id,name,type`. Both can be reset to the built-in sample values.

## API

The API exposes interactive docs at <http://127.0.0.1:4000/docs>. POST requests use JSON.

| Endpoint | Request fields | Response |
| --- | --- | --- |
| `GET /healthz` | None | `{"status":"ok"}` |
| `POST /analyze` | `emailText`, `tone`, `taxonomy`, `entities` | `classification`, `entities`, `actions`, `reply` |
| `POST /classify` | `emailText`, `taxonomy` | Selected `labels` and `scores` for the full taxonomy |
| `POST /ner` | `emailText`, `entities` | Array of matches with `match`, `id`, `type`, `start`, and `end` |
| `POST /actions` | `emailText` | Array of items with `actor`, `action`, `when`, and `confidence` |
| `POST /reply/suggest` | `emailText`, `tone`, optional `hints` | Draft `text` |

Try the combined endpoint against the mock backend.

```bash
curl --fail-with-body http://127.0.0.1:4000/analyze \
  -H 'Content-Type: application/json' \
  -d '{
    "emailText": "Could you send the invoice to Acme Corp by tomorrow?",
    "tone": "concise",
    "taxonomy": ["BILLING", "SCHEDULING"],
    "entities": [{"id": "ACC-001", "name": "Acme Corp", "type": "Account"}]
  }'
```

For `/reply/suggest`, `hints` is an optional array of strings. The `/analyze` response includes a `reply` object with `tone` and `text`. Entity offsets are zero-based Unicode character positions, with `start` inclusive and `end` exclusive. Action dates use `YYYY-MM-DD` or `null` when a date is absent or unsupported. Scores and confidence values range from 0 to 1.

## How it works

- [`frontend/`](frontend/) contains the React and TypeScript single-page app, its API client, and browser tests. Regenerating a reply calls only `/reply/suggest`.
- [`backend/`](backend/) contains the FastAPI service and Pydantic schemas. For `/analyze`, the backend matches catalog entities in code and makes two concurrent gateway calls, one for classification and one for actions plus the reply. Code validates the outputs and resolves dates.
- [`backend/baml_src/`](backend/baml_src/) contains the live provider prompts and types. The generated client lives in [`backend/src/app/baml_client/`](backend/src/app/baml_client/).
- The [implementation notes](docs/IMPLEMENTATION_NOTES.md) describe design decisions, prototype limitations, and recorded test results.

## Real-provider runs

To use a live model, copy `backend/.env.example` to `backend/.env`. Set `LLM_PROVIDER=baml` and fill in `BAML_LLM_PROVIDER`, `BAML_LLM_MODEL`, and `BAML_LLM_API_KEY`. The supported provider settings are `openai`, `openai-generic`, `anthropic`, and `google-ai`. Set `BAML_LLM_BASE_URL` if you use a custom endpoint.

From `backend/`, start the service with the environment file.

```bash
uv run --env-file .env uvicorn src.app.main:app --host 127.0.0.1 --port 4000
```

The application processes email in memory. Mock mode keeps model processing local. In live mode, email text used for classification, action extraction, and reply drafting is sent to the configured provider. Live calls may incur charges and are subject to the provider's data handling policy. Keep credentials in the ignored `.env` file.

For a manual live PromptFoo evaluation, first install the dependencies with `npm ci` in `backend/promptfoo/`. Then run `node --env-file=.env promptfoo/scripts/run-eval.mjs real` from `backend/`. The evaluation uses the synthetic cases in [`backend/promptfoo/datasets/emails.yaml`](backend/promptfoo/datasets/emails.yaml).

## Verification

Run each block from the repository root after completing the local dependency setup. These checks use the mock provider or test doubles.

**Backend tests and BAML validation**

```bash
cd backend
LLM_PROVIDER=mock uv run pytest tests/unit tests/integration tests/benchmarks -q
uv run baml-cli check
```

**PromptFoo evaluation**

```bash
cd backend/promptfoo
npm ci
npm run eval:ci
```

The five synthetic cases cover classification, action extraction, and reply drafting with assertions on structure and expected content.

**API functional and load checks**

Start the mock backend on port 4000 before running Newman. The functional check runs the Postman collection once. The load check runs it 50 times.

```bash
cd backend/postman
npm ci
npm run newman:test
npm run newman:load
```

**Frontend checks**

```bash
cd frontend
npm run lint
npm run build
npm run test:unit
npx playwright install chromium
npm run test:e2e
npm run test:e2e:live
```

Vitest and Testing Library cover frontend logic and components using the Vite configuration. Playwright runs the UI in Chromium. The mocked suite intercepts API requests. The full-stack suite starts Vite and FastAPI to exercise real HTTP requests and CORS with the mock LLM provider. Stop any running dev servers before the full-stack test so it can bind ports 5173 and 4000.
