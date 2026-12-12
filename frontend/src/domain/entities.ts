import Papa from 'papaparse';
import type { CatalogEntity } from '../api/types';
import { ENTITIES_MAX, ENTITY_NAME_MAX_CHARS, ENTITY_TYPE_MAX_CHARS, ID_MAX_CHARS, codePointLength } from './limits';
import { fail, ok, type Result } from './result';

const REQUIRED_HEADERS = ['id', 'name', 'type'];

function checkField(value: string, max: number, label: string, row: number): string | null {
  if (value.length === 0) return `Row ${row}: ${label} is required.`;
  if (codePointLength(value) > max) return `Row ${row}: ${label} must be ${max} characters or fewer.`;
  return null;
}

/**
 * Case-insensitive key for duplicate detection. The backend uses Python's casefold();
 * upper-then-lower is the closest built-in approximation in JavaScript.
 */
function nameKey(name: string): string {
  return name.toUpperCase().toLowerCase();
}

/**
 * Parses an entity catalog CSV with the headers id,name,type. Cell values are trimmed.
 * Extra columns make a row invalid so that silently dropped data is never possible.
 */
export function parseEntitiesCsv(text: string): Result<CatalogEntity[]> {
  const parsed = Papa.parse<Record<string, string | undefined>>(text, {
    header: true,
    delimiter: ',',
    skipEmptyLines: 'greedy',
    transformHeader: (header) => header.replace(/^﻿/, '').trim().toLowerCase(),
  });

  const fields = parsed.meta.fields ?? [];
  const missing = REQUIRED_HEADERS.filter((header) => !fields.includes(header));
  if (missing.length > 0) {
    return fail(`The CSV must have the headers id,name,type. Missing: ${missing.join(', ')}.`);
  }

  // The delimiter is fixed to ',', so the only structural errors are quoting and column-count problems.
  const structural = parsed.errors[0];
  if (structural) {
    const row = typeof structural.row === 'number' ? ` in row ${structural.row + 1}` : '';
    const reason =
      structural.type === 'FieldMismatch'
        ? 'does not match the number of headers'
        : 'could not be parsed';
    return fail(`The CSV has a line that ${reason}${row}. Each row must have exactly id, name and type.`);
  }

  if (parsed.data.length > ENTITIES_MAX) {
    return fail(`The catalog can have at most ${ENTITIES_MAX} entities; this file has ${parsed.data.length}.`);
  }

  const entities: CatalogEntity[] = [];
  const seenNames = new Set<string>();

  for (const [index, record] of parsed.data.entries()) {
    const row = index + 1;
    const id = (record.id ?? '').trim();
    const name = (record.name ?? '').trim();
    const type = (record.type ?? '').trim();

    const problem =
      checkField(id, ID_MAX_CHARS, 'id', row) ??
      checkField(name, ENTITY_NAME_MAX_CHARS, 'name', row) ??
      checkField(type, ENTITY_TYPE_MAX_CHARS, 'type', row);
    if (problem) return fail(problem);

    const key = nameKey(name);
    if (seenNames.has(key)) {
      return fail(`Row ${row}: the name duplicates an earlier entity. Names must be unique, ignoring case.`);
    }
    seenNames.add(key);

    entities.push({ id, name, type });
  }

  return ok(entities);
}
