// Limits mirrored from backend/src/app/models.py. The backend stays authoritative;
// these constants let the UI reject bad input before a network round trip.

export const EMAIL_MAX_CHARS = 20_000;
export const TAXONOMY_MAX_LABELS = 50;
export const LABEL_PATTERN = /^[A-Z][A-Z0-9_]{0,63}$/;
export const ENTITIES_MAX = 1_000;
export const ID_MAX_CHARS = 64;
export const ENTITY_NAME_MAX_CHARS = 120;
export const ENTITY_TYPE_MAX_CHARS = 64;

/** Length in Unicode code points, matching the Python len() the backend uses. */
export function codePointLength(value: string): number {
  return Array.from(value).length;
}
