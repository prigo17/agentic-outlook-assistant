// API contract types. Mirrors backend/src/app/models.py and the README.
// Frozen: change only through an approved contract revision.

export type Tone = 'professional' | 'friendly' | 'concise' | 'empathetic';

export interface CatalogEntity {
  id: string;
  name: string;
  type: string;
}

export interface EntityMatch {
  match: string;
  id: string;
  type: string;
  start: number;
  end: number;
}

export interface Classification {
  labels: string[];
  scores: Record<string, number>;
}

export interface ActionItem {
  actor: string;
  action: string;
  when: string | null;
  confidence: number;
}

export interface ReplyDraft {
  tone: Tone;
  text: string;
}

export interface ReplySuggestResponse {
  text: string;
}

export interface AnalyzeRequest {
  emailText: string;
  tone: Tone;
  taxonomy: string[];
  entities: CatalogEntity[];
}

export interface AnalyzeResponse {
  classification: Classification;
  entities: EntityMatch[];
  actions: ActionItem[];
  reply: ReplyDraft;
}

export interface ClassifyRequest {
  emailText: string;
  taxonomy: string[];
}

export type ClassifyResponse = Classification;

export interface NerRequest {
  emailText: string;
  entities: CatalogEntity[];
}

export type NerResponse = EntityMatch[];

export interface ActionsRequest {
  emailText: string;
}

export type ActionsResponse = ActionItem[];

export interface ReplySuggestRequest {
  emailText: string;
  tone: Tone;
  hints?: string[];
}

export interface LlmErrorBody {
  detail: { code: 'llm_unavailable' | 'llm_output_invalid' };
}
