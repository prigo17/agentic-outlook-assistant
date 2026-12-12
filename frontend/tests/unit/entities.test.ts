import { describe, expect, it } from 'vitest';
import { parseEntitiesCsv } from '../../src/domain/entities';

function csv(...lines: string[]): string {
  return lines.join('\n');
}

describe('parseEntitiesCsv', () => {
  it('parses valid rows into catalog entities', () => {
    const result = parseEntitiesCsv(csv('id,name,type', 'ACC-001,Acme Corp,Account', 'PROD-42,SignalDesk,Product'));
    expect(result).toEqual({
      ok: true,
      value: [
        { id: 'ACC-001', name: 'Acme Corp', type: 'Account' },
        { id: 'PROD-42', name: 'SignalDesk', type: 'Product' },
      ],
    });
  });

  it('uses a real CSV parser for quoted fields and embedded commas', () => {
    const result = parseEntitiesCsv(csv('id,name,type', 'PERSON-7,"Doe, Jane",Person'));
    expect(result).toEqual({ ok: true, value: [{ id: 'PERSON-7', name: 'Doe, Jane', type: 'Person' }] });
  });

  it('accepts a header with a byte order mark and mixed-case header names', () => {
    const result = parseEntitiesCsv('﻿ID,Name,TYPE\nACC-001,Acme Corp,Account');
    expect(result.ok).toBe(true);
  });

  it('trims cell values and ignores blank lines', () => {
    const result = parseEntitiesCsv(csv('id,name,type', '  ACC-001 , Acme Corp ,Account', '', '   '));
    expect(result).toEqual({ ok: true, value: [{ id: 'ACC-001', name: 'Acme Corp', type: 'Account' }] });
  });

  it('accepts a header-only file as an empty catalog', () => {
    expect(parseEntitiesCsv('id,name,type')).toEqual({ ok: true, value: [] });
  });

  it('reports every missing required header', () => {
    expect(parseEntitiesCsv('id,label\nACC-001,Acme')).toEqual({
      ok: false,
      error: 'The CSV must have the headers id,name,type. Missing: name, type.',
    });
  });

  it('rejects rows with more or fewer columns than the header', () => {
    const extra = parseEntitiesCsv(csv('id,name,type', 'ACC-001,Acme Corp,Account,surplus'));
    expect(extra.ok).toBe(false);
    if (!extra.ok) expect(extra.error).toContain('row 1');

    const short = parseEntitiesCsv(csv('id,name,type', 'ACC-001,Acme Corp'));
    expect(short.ok).toBe(false);
  });

  it('rejects rows with an empty id, name or type, naming the row', () => {
    expect(parseEntitiesCsv(csv('id,name,type', ',Acme Corp,Account'))).toEqual({
      ok: false,
      error: 'Row 1: id is required.',
    });
    expect(parseEntitiesCsv(csv('id,name,type', 'ACC-001,   ,Account'))).toEqual({
      ok: false,
      error: 'Row 1: name is required.',
    });
    expect(parseEntitiesCsv(csv('id,name,type', 'ACC-001,Acme Corp,'))).toEqual({
      ok: false,
      error: 'Row 1: type is required.',
    });
  });

  it('enforces length limits (id 64, name 120, type 64 characters)', () => {
    expect(parseEntitiesCsv(csv('id,name,type', `${'x'.repeat(65)},Acme,Account`)).ok).toBe(false);
    expect(parseEntitiesCsv(csv('id,name,type', `ACC-1,${'n'.repeat(121)},Account`)).ok).toBe(false);
    expect(parseEntitiesCsv(csv('id,name,type', `ACC-1,Acme,${'t'.repeat(65)}`)).ok).toBe(false);

    expect(parseEntitiesCsv(csv('id,name,type', `${'x'.repeat(64)},${'n'.repeat(120)},${'t'.repeat(64)}`)).ok).toBe(
      true,
    );
  });

  it('counts name length in code points, not UTF-16 units', () => {
    // Each emoji is two UTF-16 units but one code point, so 120 emoji is still valid.
    const names = '😀'.repeat(120);
    expect(parseEntitiesCsv(csv('id,name,type', `ACC-1,${names},Account`)).ok).toBe(true);
    expect(parseEntitiesCsv(csv('id,name,type', `ACC-1,${'😀'.repeat(121)},Account`)).ok).toBe(false);
  });

  it('rejects duplicate names regardless of case', () => {
    const result = parseEntitiesCsv(csv('id,name,type', 'ACC-001,Acme Corp,Account', 'ACC-002,ACME CORP,Account'));
    expect(result).toEqual({
      ok: false,
      error: 'Row 2: the name duplicates an earlier entity. Names must be unique, ignoring case.',
    });
  });

  it('rejects more than 1000 entities', () => {
    const rows = Array.from({ length: 1001 }, (_, index) => `ID-${index},Name ${index},Type`);
    expect(parseEntitiesCsv(csv('id,name,type', ...rows))).toEqual({
      ok: false,
      error: 'The catalog can have at most 1000 entities; this file has 1001.',
    });
  });

  it('accepts exactly 1000 entities', () => {
    const rows = Array.from({ length: 1000 }, (_, index) => `ID-${index},Name ${index},Type`);
    const result = parseEntitiesCsv(csv('id,name,type', ...rows));
    expect(result.ok && result.value.length).toBe(1000);
  });
});
