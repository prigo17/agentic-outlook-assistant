// Shared test fixtures. Plain TypeScript with no test-runner imports so both Vitest and
// Playwright can use it. Offsets are computed from the email text, not hard-coded.
import type { AnalyzeResponse, EntityMatch } from '../../src/api/types';

export const SAMPLE_EMAIL = [
  'Hi Jane,',
  '',
  'Thanks for the quick call with Acme Corp last week. Could you send a 30-minute demo of SignalDesk next Tuesday?',
  'Our billing team also needs an invoice copy.',
  '',
  'Regards,',
  'Sam',
].join('\n');

function span(email: string, text: string): { start: number; end: number } {
  const start = email.indexOf(text);
  if (start < 0) throw new Error('fixture text not found in email');
  return { start, end: start + text.length };
}

export function sampleEntityMatches(email: string = SAMPLE_EMAIL): EntityMatch[] {
  const acme = span(email, 'Acme Corp');
  const demo = span(email, 'SignalDesk');
  return [
    { match: 'Acme Corp', id: 'ACC-001', type: 'Account', start: acme.start, end: acme.end },
    { match: 'SignalDesk', id: 'PROD-42', type: 'Product', start: demo.start, end: demo.end },
  ];
}

export function sampleAnalyzeResponse(email: string = SAMPLE_EMAIL): AnalyzeResponse {
  return {
    classification: {
      labels: ['FEATURE_REQUEST', 'BILLING'],
      scores: { FEATURE_REQUEST: 0.89, BILLING: 0.71, BUG: 0.12 },
    },
    entities: sampleEntityMatches(email),
    actions: [
      { actor: 'Me', action: 'Send a 30-minute demo of SignalDesk', when: '2026-11-10', confidence: 0.82 },
      { actor: 'Me', action: 'Send an invoice copy to the billing team', when: null, confidence: 0.55 },
    ],
    reply: {
      tone: 'professional',
      text: 'Hi Jane,\n\nThank you for following up. I will send a 30-minute SignalDesk demo for next Tuesday.\n\nBest regards,\nSam',
    },
  };
}

export const SAMPLE_REPLY_AFTER_REGENERATE = 'Hi Jane, thanks. Demo next Tuesday works. Invoice to follow. Sam';
