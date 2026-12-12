import { expect, test, type ConsoleMessage, type Request } from '@playwright/test';
import { SAMPLE_EMAIL } from '../fixtures/sample';

// Full-stack path with no interception: the browser talks to the real backend over HTTP and CORS.
// The backend runs with LLM_PROVIDER=mock (see playwright.live.config.ts), so these assertions use
// deterministic mock output but no generative prose. Do not add route mocks here.

const APP_ORIGIN = 'http://127.0.0.1:5173';
const API_ORIGIN = 'http://127.0.0.1:4000';
const ALLOWED_ORIGINS = new Set([APP_ORIGIN, API_ORIGIN]);

interface RecordedRequest {
  method: string;
  path: string;
}

function isValidDateOrEmpty(value: string): boolean {
  if (value === 'Not specified') return true;
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value);
  if (!match) return false;
  const [year, month, day] = [Number(match[1]), Number(match[2]), Number(match[3])];
  const date = new Date(Date.UTC(year, month - 1, day));
  return date.getUTCFullYear() === year && date.getUTCMonth() === month - 1 && date.getUTCDate() === day;
}

test.describe('live full-stack (mock provider)', () => {
  test('analyzes the sample email and regenerates a concise reply through the real backend', async ({ page }) => {
    const requests: RecordedRequest[] = [];
    const externalOrigins = new Set<string>();
    const consoleErrors: string[] = [];
    const pageErrors: string[] = [];

    page.on('request', (request: Request) => {
      const url = new URL(request.url());
      if (!ALLOWED_ORIGINS.has(url.origin)) {
        // Record only the origin: request paths or bodies are not needed to explain the failure.
        externalOrigins.add(url.origin);
        return;
      }
      requests.push({ method: request.method(), path: url.pathname });
    });
    page.on('console', (message: ConsoleMessage) => {
      if (message.type() === 'error') consoleErrors.push(message.text());
    });
    page.on('pageerror', (error: Error) => {
      pageErrors.push(error.message);
    });

    const postCount = (path: string) =>
      requests.filter((request) => request.method === 'POST' && request.path === path).length;

    await page.goto('/');
    await expect(page.getByRole('heading', { name: 'SigMint' })).toBeVisible();

    await page.getByLabel('Email text').fill(SAMPLE_EMAIL);
    await page.getByRole('button', { name: 'Analyze email' }).click();

    await expect(page.getByRole('heading', { name: 'Results' })).toBeVisible();

    // Classification: the mock labels for the sample email.
    const labels = page.getByRole('list', { name: 'Matched classification labels' });
    await expect(labels).toContainText('BILLING');
    await expect(labels).toContainText('SCHEDULING');

    // Catalog entities found by deterministic NER.
    await expect(page.getByRole('row', { name: /ACC-001/ })).toContainText('Acme Corp');
    await expect(page.getByRole('row', { name: /PROD-42/ })).toContainText('SignalDesk');

    // Actions: at least one row, each with a valid date or the empty presentation.
    const actionRows = page.getByRole('region', { name: 'Action items table, scrollable' }).locator('tbody tr');
    await expect(actionRows.first()).toBeVisible();
    const actionCount = await actionRows.count();
    expect(actionCount).toBeGreaterThan(0);
    for (let index = 0; index < actionCount; index += 1) {
      const when = (await actionRows.nth(index).locator('td').nth(2).innerText()).trim();
      expect(isValidDateOrEmpty(when), `action ${index + 1} has an unexpected date presentation`).toBe(true);
    }

    // Reply: non-blank draft in the default professional tone.
    const reply = page.getByLabel('Reply text (read-only)');
    await expect(reply).toBeVisible();
    const originalReply = await reply.inputValue();
    expect(originalReply.trim()).not.toBe('');

    expect(postCount('/analyze')).toBe(1);

    // Regenerate with the concise tone. Wait for the reply response before asserting on counts.
    const replyResponse = page.waitForResponse(
      (response) => response.url() === `${API_ORIGIN}/reply/suggest` && response.request().method() === 'POST',
    );
    await page.getByLabel('Tone', { exact: true }).selectOption('concise');
    await page.getByRole('button', { name: 'Regenerate reply' }).click();
    expect((await replyResponse).ok()).toBe(true);

    await expect(reply).not.toHaveValue(originalReply);
    const regeneratedReply = await reply.inputValue();
    expect(regeneratedReply.trim()).not.toBe('');

    const replySection = page.getByRole('region', { name: 'Draft reply' });
    await expect(replySection.locator('strong')).toHaveText('Concise');

    expect(postCount('/reply/suggest')).toBe(1);
    expect(postCount('/analyze')).toBe(1);

    // Browser-side guards: no failed JavaScript, no console errors, and no traffic outside the two local servers.
    expect(pageErrors, 'uncaught page errors').toEqual([]);
    expect(consoleErrors, 'browser console errors').toEqual([]);
    expect([...externalOrigins], 'requests outside the local app and API').toEqual([]);
  });
});
