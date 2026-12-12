import { EMAIL_MAX_CHARS } from '../domain/limits';

interface EmailInputProps {
  value: string;
  characterCount: number;
  error: string | null;
  onChange: (value: string) => void;
  onFileSelect: (file: File) => void;
}

const COUNTER_ID = 'email-counter';
const ERROR_ID = 'email-error';

export function EmailInput({ value, characterCount, error, onChange, onFileSelect }: EmailInputProps) {
  const describedBy = [COUNTER_ID, error ? ERROR_ID : null].filter(Boolean).join(' ');

  return (
    <div className="field">
      <label htmlFor="email-text" className="field-label">
        Email text
      </label>
      <textarea
        id="email-text"
        className="email-textarea"
        rows={12}
        spellCheck={false}
        value={value}
        placeholder="Paste the email here, or upload a .txt or .eml file."
        aria-invalid={error ? true : undefined}
        aria-describedby={describedBy}
        onChange={(event) => onChange(event.target.value)}
      />
      <div className="field-meta">
        <p id={COUNTER_ID} className="muted">
          {characterCount.toLocaleString('en-US')} of {EMAIL_MAX_CHARS.toLocaleString('en-US')} characters
        </p>
        <div className="file-picker">
          <label htmlFor="email-file">Upload .txt or .eml</label>
          <input
            id="email-file"
            type="file"
            accept=".txt,.eml,text/plain,message/rfc822"
            onChange={(event) => {
              const file = event.target.files?.[0];
              // Reset so selecting the same file again still fires a change event.
              event.target.value = '';
              if (file) onFileSelect(file);
            }}
          />
        </div>
      </div>
      {error ? (
        <p id={ERROR_ID} role="alert" className="field-error">
          {error}
        </p>
      ) : null}
    </div>
  );
}
