import { EMAIL_MAX_CHARS, codePointLength } from './limits';

/** Upper bound on bytes read from a single upload before any decoding happens. */
export const MAX_UPLOAD_BYTES = 1_000_000;

const ALLOWED_UPLOAD_EXTENSION = /\.(txt|eml)$/i;

/** Returns a user-facing message, or null when the email may be sent. */
export function validateEmailText(text: string): string | null {
  if (text.trim().length === 0) {
    return 'Paste or upload an email before analyzing.';
  }
  if (codePointLength(text) > EMAIL_MAX_CHARS) {
    return `Email must be ${EMAIL_MAX_CHARS.toLocaleString('en-US')} characters or fewer.`;
  }
  return null;
}

export function validateEmailUpload(file: { name: string; size: number }): string | null {
  if (!ALLOWED_UPLOAD_EXTENSION.test(file.name)) {
    return 'Upload a .txt or .eml file.';
  }
  if (file.size > MAX_UPLOAD_BYTES) {
    return `File is too large. Emails must be ${EMAIL_MAX_CHARS.toLocaleString('en-US')} characters or fewer.`;
  }
  return null;
}

export interface Snippet {
  leading: boolean;
  before: string;
  match: string;
  after: string;
  trailing: boolean;
}

/**
 * Builds display context around a match. Offsets are half-open [start, end) and
 * count Unicode code points, matching the backend's Python string indices.
 * Returns null when the offsets do not describe a span inside the email.
 */
export function buildSnippet(email: string, start: number, end: number, radius = 40): Snippet | null {
  const chars = Array.from(email);
  if (!Number.isInteger(start) || !Number.isInteger(end)) return null;
  if (start < 0 || end <= start || end > chars.length) return null;

  const from = Math.max(0, start - radius);
  const to = Math.min(chars.length, end + radius);
  const collapse = (value: string) => value.replace(/\s+/g, ' ');

  return {
    leading: from > 0,
    before: collapse(chars.slice(from, start).join('')),
    match: collapse(chars.slice(start, end).join('')),
    after: collapse(chars.slice(end, to).join('')),
    trailing: to < chars.length,
  };
}
