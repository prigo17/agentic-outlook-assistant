import { LABEL_PATTERN, TAXONOMY_MAX_LABELS } from './limits';
import { fail, ok, type Result } from './result';

/** Enforces the frozen taxonomy contract: 1–50 unique labels matching LABEL_PATTERN. */
export function validateTaxonomy(labels: readonly string[]): Result<string[]> {
  if (labels.length === 0) {
    return fail('The taxonomy needs at least one label.');
  }
  if (labels.length > TAXONOMY_MAX_LABELS) {
    return fail(`The taxonomy can have at most ${TAXONOMY_MAX_LABELS} labels.`);
  }

  // Labels are not echoed back in errors: they come from a user file and only the position is needed.
  const seen = new Set<string>();
  for (const [index, label] of labels.entries()) {
    const position = index + 1;
    if (!LABEL_PATTERN.test(label)) {
      return fail(
        `Label ${position} is invalid. Labels must start with A–Z, use only A–Z, 0–9 and underscores, and be at most 64 characters (for example FEATURE_REQUEST).`,
      );
    }
    if (seen.has(label)) {
      return fail(`Label ${position} is a duplicate. Each label must be unique.`);
    }
    seen.add(label);
  }

  return ok([...labels]);
}

export function parseTaxonomyJson(text: string): Result<string[]> {
  let parsed: unknown;
  try {
    parsed = JSON.parse(text);
  } catch {
    return fail('The taxonomy file is not valid JSON.');
  }
  if (!Array.isArray(parsed) || !parsed.every((item) => typeof item === 'string')) {
    return fail('The taxonomy JSON must be an array of strings, for example ["BILLING", "BUG"].');
  }
  return validateTaxonomy(parsed);
}

/** One label per line; blank lines are ignored and surrounding whitespace is trimmed. */
export function parseTaxonomyLines(text: string): Result<string[]> {
  const labels = text
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter((line) => line.length > 0);
  return validateTaxonomy(labels);
}

export function parseTaxonomyFile(fileName: string, text: string): Result<string[]> {
  if (/\.json$/i.test(fileName)) return parseTaxonomyJson(text);
  if (/\.txt$/i.test(fileName)) return parseTaxonomyLines(text);
  return fail('Upload a .json or .txt taxonomy file.');
}
