import type { CatalogEntity, Tone } from '../api/types';

export interface RuntimeConfig {
  taxonomy: string[];
  entities: CatalogEntity[];
}

// Sample configuration taken from the README example.
export const DEFAULT_TAXONOMY: readonly string[] = ['BILLING', 'BUG', 'FEATURE_REQUEST', 'SCHEDULING', 'SALES'];

export const DEFAULT_ENTITIES: readonly CatalogEntity[] = [
  { id: 'ACC-001', name: 'Acme Corp', type: 'Account' },
  { id: 'PROD-42', name: 'SignalDesk', type: 'Product' },
  { id: 'PERSON-7', name: 'Jane Doe', type: 'Person' },
];

export function defaultConfig(): RuntimeConfig {
  return {
    taxonomy: [...DEFAULT_TAXONOMY],
    entities: DEFAULT_ENTITIES.map((entity) => ({ ...entity })),
  };
}

export const DEFAULT_TONE: Tone = 'professional';

export const TONE_OPTIONS: ReadonlyArray<{ value: Tone; label: string }> = [
  { value: 'professional', label: 'Professional' },
  { value: 'friendly', label: 'Friendly' },
  { value: 'concise', label: 'Concise' },
  { value: 'empathetic', label: 'Empathetic' },
];

export function toneLabel(tone: Tone): string {
  return TONE_OPTIONS.find((option) => option.value === tone)?.label ?? tone;
}
