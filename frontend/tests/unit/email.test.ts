import { describe, expect, it } from 'vitest';
import { buildSnippet, validateEmailText, validateEmailUpload } from '../../src/domain/email';

describe('validateEmailText', () => {
  it.each(['', '   ', '\n\t  \n'])('rejects blank input %j', (text) => {
    expect(validateEmailText(text)).toBe('Paste or upload an email before analyzing.');
  });

  it('accepts text at exactly 20,000 characters', () => {
    expect(validateEmailText('a'.repeat(20_000))).toBeNull();
  });

  it('rejects text over 20,000 characters', () => {
    expect(validateEmailText('a'.repeat(20_001))).toBe('Email must be 20,000 characters or fewer.');
  });

  it('counts code points, so 20,000 emoji are accepted', () => {
    expect(validateEmailText('😀'.repeat(20_000))).toBeNull();
    expect(validateEmailText('😀'.repeat(20_001))).not.toBeNull();
  });
});

describe('validateEmailUpload', () => {
  it.each(['mail.txt', 'MAIL.EML', 'thread.eml'])('accepts %s', (name) => {
    expect(validateEmailUpload({ name, size: 100 })).toBeNull();
  });

  it('rejects other file types', () => {
    expect(validateEmailUpload({ name: 'mail.pdf', size: 100 })).toBe('Upload a .txt or .eml file.');
    expect(validateEmailUpload({ name: 'mail', size: 100 })).toBe('Upload a .txt or .eml file.');
  });

  it('rejects files that are too large to be a valid email', () => {
    expect(validateEmailUpload({ name: 'huge.txt', size: 5_000_000 })).toMatch(/too large/);
  });
});

describe('buildSnippet', () => {
  const email = 'Hi Jane, Acme Corp wants a demo next week. Thanks.';

  it('returns surrounding context around the matched span', () => {
    const start = email.indexOf('Acme Corp');
    const snippet = buildSnippet(email, start, start + 'Acme Corp'.length, 6);
    expect(snippet).toEqual({
      leading: true,
      before: 'Jane, ',
      match: 'Acme Corp',
      after: ' wants',
      trailing: true,
    });
  });

  it('marks the start and end of the email without ellipses', () => {
    const snippet = buildSnippet('Acme', 0, 4, 40);
    expect(snippet).toEqual({ leading: false, before: '', match: 'Acme', after: '', trailing: false });
  });

  it('uses code point offsets, matching the backend', () => {
    const text = '😀 Acme';
    // The emoji is one code point, so Acme starts at index 2.
    const snippet = buildSnippet(text, 2, 6, 40);
    expect(snippet?.match).toBe('Acme');
  });

  it('collapses line breaks so the snippet fits in a table cell', () => {
    const text = 'Line one\n\nAcme\nLine two';
    const snippet = buildSnippet(text, 10, 14, 40);
    expect(snippet?.before).toBe('Line one ');
    expect(snippet?.after).toBe(' Line two');
  });

  it.each([
    ['negative start', -1, 4],
    ['empty span', 3, 3],
    ['end beyond text', 0, 999],
    ['non-integer offset', 0.5, 4],
  ])('returns null for invalid offsets (%s)', (_name, start, end) => {
    expect(buildSnippet('Acme Corp', start, end)).toBeNull();
  });
});
