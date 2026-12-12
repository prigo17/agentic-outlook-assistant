#!/usr/bin/env node
// Runs PromptFoo with fixed, non-persistent flags.
//
//   node scripts/run-eval.mjs mock   CI-safe local run, mock provider
//   node scripts/run-eval.mjs ci     same as mock, serial, for CI
//   node scripts/run-eval.mjs real   MANUAL ONLY: BamlLLMGateway, makes paid LLM calls
//
// mock and ci strip every live BAML_* variable from the environment, so they
// cannot reach a provider even if a key is set in the shell.

import { spawnSync } from 'node:child_process';
import { existsSync, mkdtempSync, rmSync } from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const packageRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const backendRoot = path.resolve(packageRoot, '..');

const MODES = {
  mock: { config: 'promptfooconfig.yaml', concurrency: '4', live: false },
  ci: { config: 'promptfooconfig.yaml', concurrency: '1', live: false },
  real: { config: 'promptfooconfig.real.yaml', concurrency: '1', live: true },
};

const LIVE_VARIABLES = ['BAML_LLM_PROVIDER', 'BAML_LLM_MODEL', 'BAML_LLM_API_KEY', 'BAML_LLM_BASE_URL'];

const mode = process.argv[2];
const settings = MODES[mode];
if (!settings) {
  console.error(`Usage: node scripts/run-eval.mjs <${Object.keys(MODES).join('|')}>`);
  process.exit(2);
}

function resolvePython() {
  const venvPython =
    process.platform === 'win32'
      ? path.join(backendRoot, '.venv', 'Scripts', 'python.exe')
      : path.join(backendRoot, '.venv', 'bin', 'python');
  if (existsSync(venvPython)) return venvPython;
  if (process.env.PROMPTFOO_PYTHON) return process.env.PROMPTFOO_PYTHON;
  console.warn(
    'backend/.venv not found; falling back to python3. Run `cd backend && uv sync --python 3.12` for the pinned environment.',
  );
  return 'python3';
}

const env = {
  ...process.env,
  PROMPTFOO_PYTHON: resolvePython(),
  PROMPTFOO_CACHE_ENABLED: 'false',
  PROMPTFOO_DISABLE_TELEMETRY: '1',
  PROMPTFOO_DISABLE_UPDATE: '1',
  PROMPTFOO_DISABLE_SHARING: '1',
  PROMPTFOO_DISABLE_REMOTE_GENERATION: '1',
  PROMPTFOO_DISABLE_REDTEAM_REMOTE_GENERATION: '1',
  // File logs can contain prompts, email text and model output. Keep them off.
  PROMPTFOO_DISABLE_DEBUG_LOG: '1',
  PROMPTFOO_DISABLE_ERROR_LOG: '1',
};

if (settings.live) {
  // Check presence only. Values are never printed.
  const required = LIVE_VARIABLES.filter((name) => name !== 'BAML_LLM_BASE_URL');
  const absent = required.filter((name) => !process.env[name]?.trim());
  if (absent.length > 0) {
    console.error(`eval:real needs these environment variables set: ${absent.join(', ')}`);
    process.exit(1);
  }
  env.LLM_PROVIDER = 'baml';
} else {
  for (const name of LIVE_VARIABLES) delete env[name];
  env.LLM_PROVIDER = 'mock';
}

// Every run gets its own PromptFoo config, cache and log directories. They are
// deleted when PromptFoo exits, so nothing is kept between runs.
let tempRoot;
try {
  tempRoot = mkdtempSync(path.join(os.tmpdir(), 'sigmint-promptfoo-'));
} catch {
  console.error('Failed to create a temporary PromptFoo directory.');
  process.exit(1);
}
env.PROMPTFOO_CONFIG_DIR = path.join(tempRoot, 'config');
env.PROMPTFOO_CACHE_PATH = path.join(tempRoot, 'cache');
env.PROMPTFOO_LOG_DIR = path.join(tempRoot, 'logs');

const args = [
  '--no-install',
  'promptfoo',
  'eval',
  '--config',
  settings.config,
  '--no-cache',
  '--no-write',
  '--no-share',
  '--no-table',
  '--no-progress-bar',
  '--max-concurrency',
  settings.concurrency,
];

let result;
try {
  result = spawnSync('npx', args, {
    cwd: packageRoot,
    env,
    stdio: 'inherit',
    shell: process.platform === 'win32',
  });
} finally {
  rmSync(tempRoot, { recursive: true, force: true });
}

if (result.error) {
  console.error(`Failed to start PromptFoo: ${result.error.code ?? 'unknown error'}`);
  process.exit(1);
}
// Preserve PromptFoo's own exit status. A signal-terminated run counts as failure.
process.exit(result.status ?? 1);
