import { describe, expect, it } from 'vitest';
import { parseTaxonomyFile, parseTaxonomyJson, parseTaxonomyLines, validateTaxonomy } from '../../src/domain/taxonomy';

describe('parseTaxonomyJson', () => {
  it('accepts a JSON array of valid labels', () => {
    expect(parseTaxonomyJson('["BILLING","BUG","FEATURE_REQUEST"]')).toEqual({
      ok: true,
      value: ['BILLING', 'BUG', 'FEATURE_REQUEST'],
    });
  });

  it('rejects text that is not JSON', () => {
    const result = parseTaxonomyJson('BILLING, BUG');
    expect(result).toEqual({ ok: false, error: 'The taxonomy file is not valid JSON.' });
  });

  it('rejects JSON that is not an array of strings', () => {
    for (const text of ['{"labels":["BILLING"]}', '[1,2]', '["BILLING",null]', '"BILLING"']) {
      expect(parseTaxonomyJson(text).ok).toBe(false);
    }
  });
});

describe('parseTaxonomyLines', () => {
  it('reads one label per line, trimming whitespace and skipping blank lines', () => {
    expect(parseTaxonomyLines('BILLING\r\n  BUG  \n\nSALES\n')).toEqual({
      ok: true,
      value: ['BILLING', 'BUG', 'SALES'],
    });
  });

  it('treats a leading byte order mark as whitespace', () => {
    expect(parseTaxonomyLines('﻿BILLING\nBUG')).toEqual({ ok: true, value: ['BILLING', 'BUG'] });
  });
});

describe('validateTaxonomy', () => {
  it('rejects an empty taxonomy', () => {
    expect(validateTaxonomy([])).toEqual({ ok: false, error: 'The taxonomy needs at least one label.' });
  });

  it('rejects more than 50 labels', () => {
    const labels = Array.from({ length: 51 }, (_, index) => `LABEL_${index}`);
    expect(validateTaxonomy(labels)).toEqual({
      ok: false,
      error: 'The taxonomy can have at most 50 labels.',
    });
  });

  it('accepts exactly 50 labels', () => {
    const labels = Array.from({ length: 50 }, (_, index) => `LABEL_${index}`);
    expect(validateTaxonomy(labels).ok).toBe(true);
  });

  it.each([
    ['lowercase', 'billing'],
    ['leading digit', '1BILLING'],
    ['leading underscore', '_BILLING'],
    ['hyphen', 'FEATURE-REQUEST'],
    ['space', 'FEATURE REQUEST'],
    ['65 characters', `A${'B'.repeat(64)}`],
    ['empty', ''],
  ])('rejects an invalid label (%s)', (_name, label) => {
    expect(validateTaxonomy(['BILLING', label]).ok).toBe(false);
  });

  it('accepts a 64-character label', () => {
    expect(validateTaxonomy([`A${'B'.repeat(63)}`]).ok).toBe(true);
  });

  it('rejects duplicate labels', () => {
    expect(validateTaxonomy(['BILLING', 'BUG', 'BILLING'])).toEqual({
      ok: false,
      error: 'Label 3 is a duplicate. Each label must be unique.',
    });
  });

  it('does not echo user-supplied label text in errors', () => {
    const result = validateTaxonomy(['secret-label-value']);
    expect(result.ok).toBe(false);
    if (!result.ok) expect(result.error).not.toContain('secret-label-value');
  });
});

describe('parseTaxonomyFile', () => {
  it('routes .json files to the JSON parser', () => {
    expect(parseTaxonomyFile('taxonomy.JSON', '["SALES"]')).toEqual({ ok: true, value: ['SALES'] });
  });

  it('routes .txt files to the line parser', () => {
    expect(parseTaxonomyFile('labels.txt', 'SALES\nBUG')).toEqual({ ok: true, value: ['SALES', 'BUG'] });
  });

  it('rejects other file types', () => {
    expect(parseTaxonomyFile('labels.csv', 'SALES')).toEqual({
      ok: false,
      error: 'Upload a .json or .txt taxonomy file.',
    });
  });
});
