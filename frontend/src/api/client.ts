import type {
  AnalyzeRequest,
  AnalyzeResponse,
  ReplySuggestRequest,
  ReplySuggestResponse,
} from './types';

// Only fixed, user-safe strings are ever shown. Server and provider bodies are never
// displayed or logged; the only thing read from an error body is a known error code.

const DEFAULT_API_BASE_URL = 'http://localhost:4000';
const KNOWN_ERROR_CODES = new Set(['llm_unavailable', 'llm_output_invalid']);

const MESSAGES = {
  network: 'Could not reach the SigMint service. Check that the backend is running and try again.',
  invalidResponse: 'The SigMint service returned an unexpected response. Try again.',
  llmUnavailable: 'The language model is unavailable right now. Try again shortly.',
  llmInvalid: 'The service could not produce a reliable result for this email. Try again.',
  rejected: 'The service rejected the request. Check the email text and configuration, then try again.',
  rateLimited: 'Too many requests. Wait a moment and try again.',
  generic: 'Something went wrong on the SigMint service. Try again.',
} as const;

export type ApiErrorKind = 'network' | 'http' | 'invalid_response';

export class ApiError extends Error {
  readonly kind: ApiErrorKind;
  readonly status: number | null;
  readonly code: string | null;

  constructor(kind: ApiErrorKind, message: string, status: number | null = null, code: string | null = null) {
    super(message);
    this.name = 'ApiError';
    this.kind = kind;
    this.status = status;
    this.code = code;
  }
}

export function getApiBaseUrl(): string {
  const configured: unknown = import.meta.env.VITE_API_BASE_URL;
  const base = typeof configured === 'string' && configured.trim() !== '' ? configured.trim() : DEFAULT_API_BASE_URL;
  return base.replace(/\/+$/, '');
}

/** Maps any thrown value to a message that is safe to display. */
export function toUserMessage(error: unknown): string {
  return error instanceof ApiError ? error.message : MESSAGES.generic;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function isAnalyzeResponse(value: unknown): value is AnalyzeResponse {
  return (
    isRecord(value) &&
    isRecord(value.classification) &&
    Array.isArray(value.classification.labels) &&
    isRecord(value.classification.scores) &&
    Array.isArray(value.entities) &&
    Array.isArray(value.actions) &&
    isRecord(value.reply) &&
    typeof value.reply.tone === 'string' &&
    typeof value.reply.text === 'string'
  );
}

function isReplySuggestResponse(value: unknown): value is ReplySuggestResponse {
  return isRecord(value) && typeof value.text === 'string';
}

async function readJsonSafely(response: Response): Promise<unknown> {
  try {
    return await response.json();
  } catch {
    return undefined;
  }
}

function readErrorCode(body: unknown): string | null {
  if (isRecord(body) && isRecord(body.detail) && typeof body.detail.code === 'string') {
    return KNOWN_ERROR_CODES.has(body.detail.code) ? body.detail.code : null;
  }
  return null;
}

function messageForFailure(status: number, code: string | null): string {
  if (code === 'llm_unavailable') return MESSAGES.llmUnavailable;
  if (code === 'llm_output_invalid') return MESSAGES.llmInvalid;
  if (status === 429) return MESSAGES.rateLimited;
  if (status >= 400 && status < 500) return MESSAGES.rejected;
  return MESSAGES.generic;
}

async function postJson<T>(path: string, body: unknown, isExpected: (value: unknown) => value is T): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${getApiBaseUrl()}${path}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
      body: JSON.stringify(body),
    });
  } catch {
    throw new ApiError('network', MESSAGES.network);
  }

  if (!response.ok) {
    const code = readErrorCode(await readJsonSafely(response));
    throw new ApiError('http', messageForFailure(response.status, code), response.status, code);
  }

  const payload = await readJsonSafely(response);
  if (!isExpected(payload)) {
    throw new ApiError('invalid_response', MESSAGES.invalidResponse, response.status);
  }
  return payload;
}

export function analyzeEmail(request: AnalyzeRequest): Promise<AnalyzeResponse> {
  return postJson('/analyze', request, isAnalyzeResponse);
}

export function suggestReply(request: ReplySuggestRequest): Promise<ReplySuggestResponse> {
  return postJson('/reply/suggest', request, isReplySuggestResponse);
}
