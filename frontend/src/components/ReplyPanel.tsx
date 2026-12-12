import type { ReplyDraft } from '../api/types';
import { toneLabel } from '../domain/config';

export interface StatusMessage {
  kind: 'success' | 'error';
  text: string;
}

interface ReplyPanelProps {
  reply: ReplyDraft;
  regenerating: boolean;
  error: string | null;
  copyMessage: StatusMessage | null;
  onRegenerate: () => void;
  onCopy: () => void;
}

export function ReplyPanel({ reply, regenerating, error, copyMessage, onRegenerate, onCopy }: ReplyPanelProps) {
  return (
    <section className="card" aria-labelledby="reply-heading">
      <h2 id="reply-heading">Draft reply</h2>
      <p className="muted">
        Tone: <strong>{toneLabel(reply.tone)}</strong>. Choose a tone above and regenerate to change the draft.
      </p>

      <div className="field">
        <label htmlFor="reply-text">Reply text (read-only)</label>
        <textarea id="reply-text" className="reply-textarea" value={reply.text} readOnly rows={8} aria-busy={regenerating} />
      </div>

      <div className="actions">
        <button type="button" className="button-secondary" onClick={onRegenerate} disabled={regenerating}>
          {regenerating ? 'Regenerating…' : 'Regenerate reply'}
        </button>
        <button type="button" className="button-secondary" onClick={onCopy}>
          Copy reply
        </button>
      </div>

      <p
        className={copyMessage?.kind === 'error' ? 'field-error' : 'status-success'}
        role={copyMessage?.kind === 'error' ? 'alert' : 'status'}
      >
        {copyMessage?.text ?? ''}
      </p>
      {error ? (
        <p role="alert" className="field-error">
          {error}
        </p>
      ) : null}
    </section>
  );
}
