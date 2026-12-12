import { afterEach, describe, expect, it, vi } from 'vitest';
import { ApiError, analyzeEmail, getApiBaseUrl, suggestReply, toUserMessage } from '../../src/api/client';
import type { AnalyzeRequest, ReplySuggestRequest } from '../../src/api/types';
import { DEFAULT_ENTITIES, DEFAULT_TAXONOMY } from '../../src/domain/config';
import { SAMPLE_EMAIL, sampleAnalyzeResponse } from '../fixtures/sample';

const analyzeRequest: AnalyzeRequest = {
  emailText: SAMPLE_EMAIL,
  tone: 'friendly',
  taxonomy: [...DEFAULT_TAXONOMY],
  entities: DEFAULT_ENTITIES.map((entity) => ({ ...entity })),
};

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

function stubFetch(implementation: (url: string, init: RequestInit) => Promise<Response>) {
  const fetchMock = vi.fn(implementation);
  vi.stubGlobal('fetch', fetchMock);
  return fetchMock;
}

async function captureError(promise: Promise<unknown>): Promise<ApiError> {
  try {
    await promise;
  } catch (error) {
    if (error instanceof ApiError) return error;
    throw error;
  }
  throw new Error('expected the promise to reject');
}

afterEach(() => {
  vi.unstubAllEnvs();
});

describe('request bodies', () => {
  it('POSTs the exact AnalyzeRequest to /analyze on the default base URL', async () => {
    const fetchMock = stubFetch(async () => jsonResponse(sampleAnalyzeResponse()));

    await analyzeEmail(analyzeRequest);

    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe('http://localhost:4000/analyze');
    expect(init.method).toBe('POST');
    expect(init.headers).toEqual({ 'Content-Type': 'application/json', Accept: 'application/json' });
    expect(JSON.parse(String(init.body))).toEqual(analyzeRequest);
  });

  it('POSTs emailText, tone and hints to /reply/suggest', async () => {
    const fetchMock = stubFetch(async () => jsonResponse({ text: 'Thanks, Sam.' }));
    const request: ReplySuggestRequest = { emailText: SAMPLE_EMAIL, tone: 'concise', hints: [] };

    const response = await suggestReply(request);

    expect(response).toEqual({ text: 'Thanks, Sam.' });
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe('http://localhost:4000/reply/suggest');
    expect(JSON.parse(String(init.body))).toEqual({ emailText: SAMPLE_EMAIL, tone: 'concise', hints: [] });
  });

  it('uses VITE_API_BASE_URL and strips trailing slashes', () => {
    vi.stubEnv('VITE_API_BASE_URL', 'https://api.example.test//');
    expect(getApiBaseUrl()).toBe('https://api.example.test');
  });

  it('falls back to the default base URL when VITE_API_BASE_URL is blank', () => {
    vi.stubEnv('VITE_API_BASE_URL', '   ');
    expect(getApiBaseUrl()).toBe('http://localhost:4000');
  });
});

describe('generic errors', () => {
  it('maps llm_unavailable to a safe message and never shows the response body', async () => {
    const consoleSpies = [vi.spyOn(console, 'log'), vi.spyOn(console, 'error'), vi.spyOn(console, 'warn')];
    stubFetch(async () =>
      jsonResponse({ detail: { code: 'llm_unavailable' }, raw: 'PROVIDER-SECRET-OUTPUT' }, 503),
    );

    const error = await captureError(analyzeEmail(analyzeRequest));

    expect(error.kind).toBe('http');
    expect(error.status).toBe(503);
    expect(error.code).toBe('llm_unavailable');
    expect(error.message).toBe('The language model is unavailable right now. Try again shortly.');
    expect(error.message).not.toContain('PROVIDER-SECRET-OUTPUT');
    for (const spy of consoleSpies) expect(spy).not.toHaveBeenCalled();
  });

  it('maps llm_output_invalid to a safe message', async () => {
    stubFetch(async () => jsonResponse({ detail: { code: 'llm_output_invalid' } }, 502));
    const error = await captureError(analyzeEmail(analyzeRequest));
    expect(error.message).toBe('The service could not produce a reliable result for this email. Try again.');
  });

  it('ignores unknown error codes and falls back to a generic 4xx message', async () => {
    stubFetch(async () => jsonResponse({ detail: { code: 'something_else', text: 'leaked detail' } }, 422));
    const error = await captureError(analyzeEmail(analyzeRequest));
    expect(error.code).toBeNull();
    expect(error.message).toBe('The service rejected the request. Check the email text and configuration, then try again.');
    expect(error.message).not.toContain('leaked detail');
  });

  it('uses a rate-limit message for 429', async () => {
    stubFetch(async () => new Response('slow down', { status: 429 }));
    const error = await captureError(analyzeEmail(analyzeRequest));
    expect(error.message).toBe('Too many requests. Wait a moment and try again.');
  });

  it('uses a generic server message for 5xx responses with a non-JSON body', async () => {
    stubFetch(async () => new Response('<html>stack trace</html>', { status: 500 }));
    const error = await captureError(analyzeEmail(analyzeRequest));
    expect(error.kind).toBe('http');
    expect(error.message).toBe('Something went wrong on the SigMint service. Try again.');
    expect(error.message).not.toContain('stack trace');
  });

  it('reports invalid JSON on a 200 response as an invalid response', async () => {
    stubFetch(async () => new Response('not json', { status: 200 }));
    const error = await captureError(analyzeEmail(analyzeRequest));
    expect(error.kind).toBe('invalid_response');
    expect(error.message).toBe('The SigMint service returned an unexpected response. Try again.');
  });

  it('rejects a 200 response whose shape does not match the contract', async () => {
    stubFetch(async () => jsonResponse({ classification: 'nope' }));
    const error = await captureError(analyzeEmail(analyzeRequest));
    expect(error.kind).toBe('invalid_response');
  });

  it('reports network failures without exposing the underlying error', async () => {
    stubFetch(async () => {
      throw new TypeError('Failed to fetch http://localhost:4000 with secret-token');
    });
    const error = await captureError(analyzeEmail(analyzeRequest));
    expect(error.kind).toBe('network');
    expect(error.message).toBe('Could not reach the SigMint service. Check that the backend is running and try again.');
    expect(error.message).not.toContain('secret-token');
  });

  it('turns unknown thrown values into the generic message', () => {
    expect(toUserMessage(new Error('internal details'))).toBe('Something went wrong on the SigMint service. Try again.');
    expect(toUserMessage(new ApiError('network', 'Could not reach the SigMint service.'))).toBe(
      'Could not reach the SigMint service.',
    );
  });
});
