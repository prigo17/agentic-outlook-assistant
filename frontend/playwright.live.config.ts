import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { defineConfig, devices } from '@playwright/test';

// Full-stack browser test: the real React app talks to the real FastAPI backend over HTTP and CORS.
// Both servers run on the mock provider. This config never reuses an existing server, because a
// process already listening on port 4000 could be configured for a live provider.

const frontendDir = path.dirname(fileURLToPath(import.meta.url));
const backendDir = path.resolve(frontendDir, '..', 'backend');

const API_PORT = 4000;
const APP_PORT = 5173;
const API_URL = `http://127.0.0.1:${API_PORT}`;
const APP_URL = `http://127.0.0.1:${APP_PORT}`;

// Inherit the shell environment, but drop every live BAML_* setting so nothing can reach a provider.
// LLM_PROVIDER is then set explicitly to the mock gateway.
const backendEnv: Record<string, string> = {};
for (const [name, value] of Object.entries(process.env)) {
  if (value !== undefined && !name.startsWith('BAML_')) backendEnv[name] = value;
}
backendEnv.LLM_PROVIDER = 'mock';

export default defineConfig({
  testDir: './tests/live',
  fullyParallel: false,
  workers: 1,
  retries: 0,
  forbidOnly: Boolean(process.env.CI),
  reporter: [['list']],
  outputDir: 'test-results/live',
  use: {
    baseURL: APP_URL,
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  projects: [
    {
      name: 'chromium-live',
      use: { ...devices['Desktop Chrome'] },
    },
  ],
  webServer: [
    {
      command: `uv run uvicorn src.app.main:app --host 127.0.0.1 --port ${API_PORT} --no-access-log`,
      cwd: backendDir,
      url: `${API_URL}/healthz`,
      env: backendEnv,
      reuseExistingServer: false,
      timeout: 120_000,
    },
    {
      command: `npm run dev -- --host 127.0.0.1 --port ${APP_PORT} --strictPort`,
      cwd: frontendDir,
      url: APP_URL,
      // Point the browser app at the 127.0.0.1 backend rather than the localhost default.
      env: { ...process.env, VITE_API_BASE_URL: API_URL },
      reuseExistingServer: false,
      timeout: 120_000,
    },
  ],
});
