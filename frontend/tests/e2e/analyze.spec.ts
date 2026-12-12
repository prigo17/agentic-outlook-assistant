import { expect, test, type Page } from '@playwright/test';
import { DEFAULT_ENTITIES, DEFAULT_TAXONOMY } from '../../src/domain/config';
import { SAMPLE_EMAIL, SAMPLE_REPLY_AFTER_REGENERATE, sampleAnalyzeResponse } from '../fixtures/sample';

const API_ORIGIN = 'http://localhost:4000';

const CORS_HEADERS = {
  'Access-Control-Allow-Origin': '*',
  'Access-Control-Allow-Headers': 'Content-Type, Accept',
  'Access-Control-Allow-Methods': 'POST, OPTIONS',
};

interface RecordedCall {
  path: string;
  body: unknown;
}

/**
 * Blocks every request except the app itself. The API is mocked per test, so any
 * unmocked call to the backend is aborted rather than reaching a real service.
 */
async function mockApi(page: Page, appOrigin: string, replyText = SAMPLE_REPLY_AFTER_REGENERATE) {
  const calls: RecordedCall[] = [];

  await page.route('**/*', (route) => {
    const origin = new URL(route.request().url()).origin;
    return origin === appOrigin ? route.fallback() : route.abort();
  });

  const respond = (path: string, payload: unknown) =>
    page.route(`${API_ORIGIN}${path}`, async (route) => {
      const request = route.request();
      if (request.method() === 'OPTIONS') {
        return route.fulfill({ status: 204, headers: CORS_HEADERS });
      }
      calls.push({ path, body: request.postDataJSON() });
      return route.fulfill({
        status: 200,
        headers: CORS_HEADERS,
        contentType: 'application/json',
        body: JSON.stringify(payload),
      });
    });

  await respond('/analyze', sampleAnalyzeResponse());
  await respond('/reply/suggest', { text: replyText });

  return {
    calls,
    count: (path: string) => calls.filter((call) => call.path === path).length,
  };
}

test.describe('SigMint analysis flow', () => {
  test('pasted email is analyzed and every result section is shown', async ({ page }, testInfo) => {
    const appOrigin = new URL(testInfo.project.use.baseURL ?? 'http://127.0.0.1:5173').origin;
    const api = await mockApi(page, appOrigin);

    await page.setViewportSize({ width: 600, height: 900 });
    await page.goto('/');
    await expect(page.getByRole('heading', { name: 'SigMint' })).toBeVisible();

    await page.getByLabel('Email text').fill(SAMPLE_EMAIL);
    await page.getByRole('button', { name: 'Analyze email' }).click();

    await expect(page.getByRole('heading', { name: 'Results' })).toBeVisible();

    const labels = page.getByRole('list', { name: 'Matched classification labels' });
    await expect(labels).toContainText('FEATURE_REQUEST');
    await expect(labels).toContainText('89%');
    await expect(labels).toContainText('BILLING');

    const acme = page.getByRole('row', { name: /ACC-001/ });
    await expect(acme).toContainText('Acme Corp');
    await expect(acme).toContainText('Account');
    await expect(acme.locator('mark')).toHaveText('Acme Corp');
    await expect(acme.locator('.snippet')).toContainText('last week');
    await expect(acme.locator('td').nth(0)).toHaveCSS('white-space', 'nowrap');
    await expect(acme.locator('td').nth(1)).toHaveCSS('white-space', 'nowrap');
    await expect(acme.locator('td').nth(2)).toHaveCSS('white-space', 'nowrap');

    const demo = page.getByRole('row', { name: /Send a 30-minute demo of SignalDesk/ });
    await expect(demo).toContainText('2026-11-10');
    await expect(demo).toContainText('82%');
    await expect(demo.locator('td').nth(2)).toHaveCSS('white-space', 'nowrap');
    await expect(demo.locator('td').nth(3)).toHaveCSS('white-space', 'nowrap');

    const tableOverflow = await page.locator('.table-wrap').evaluateAll((tables) =>
      tables.map((table) => table.scrollWidth > table.clientWidth),
    );
    expect(tableOverflow).toEqual([true, true]);

    const pageWidth = await page.locator('html').evaluate((element) => ({
      clientWidth: element.clientWidth,
      scrollWidth: element.scrollWidth,
    }));
    expect(pageWidth.scrollWidth).toBe(pageWidth.clientWidth);

    const invoice = page.getByRole('row', { name: /Send an invoice copy/ });
    await expect(invoice).toContainText('Not specified');

    const reply = page.getByLabel('Reply text (read-only)');
    await expect(reply).toHaveAttribute('readonly', '');
    await expect(reply).toHaveValue(sampleAnalyzeResponse().reply.text);

    expect(api.calls).toEqual([
      {
        path: '/analyze',
        body: {
          emailText: SAMPLE_EMAIL,
          tone: 'professional',
          taxonomy: [...DEFAULT_TAXONOMY],
          entities: DEFAULT_ENTITIES.map((entity) => ({ ...entity })),
        },
      },
    ]);
  });

  test('blank input is rejected in the browser without calling the API', async ({ page }, testInfo) => {
    const appOrigin = new URL(testInfo.project.use.baseURL ?? 'http://127.0.0.1:5173').origin;
    const api = await mockApi(page, appOrigin);

    await page.goto('/');
    await page.getByLabel('Email text').fill('   ');
    await page.getByRole('button', { name: 'Analyze email' }).click();

    await expect(page.getByRole('alert')).toContainText('Paste or upload an email before analyzing.');
    expect(api.count('/analyze')).toBe(0);
  });

  test('changing tone and regenerating updates only the reply', async ({ page }, testInfo) => {
    const appOrigin = new URL(testInfo.project.use.baseURL ?? 'http://127.0.0.1:5173').origin;
    const api = await mockApi(page, appOrigin);

    await page.goto('/');
    await page.getByLabel('Email text').fill(SAMPLE_EMAIL);
    await page.getByRole('button', { name: 'Analyze email' }).click();
    await expect(page.getByRole('heading', { name: 'Results' })).toBeVisible();

    await page.getByLabel('Tone').selectOption('concise');
    await page.getByRole('button', { name: 'Regenerate reply' }).click();

    await expect(page.getByLabel('Reply text (read-only)')).toHaveValue(SAMPLE_REPLY_AFTER_REGENERATE);
    await expect(page.locator('strong').filter({ hasText: 'Concise' })).toBeVisible();

    expect(api.count('/analyze')).toBe(1);
    expect(api.count('/reply/suggest')).toBe(1);
    expect(api.calls[1]).toEqual({
      path: '/reply/suggest',
      body: { emailText: SAMPLE_EMAIL, tone: 'concise', hints: [] },
    });

    // The rest of the results are unchanged by regeneration.
    await expect(page.getByRole('list', { name: 'Matched classification labels' })).toContainText('89%');
    await expect(page.getByRole('row', { name: /ACC-001/ })).toContainText('Acme Corp');
    await expect(page.getByRole('row', { name: /Send a 30-minute demo/ })).toContainText('82%');
  });
});
