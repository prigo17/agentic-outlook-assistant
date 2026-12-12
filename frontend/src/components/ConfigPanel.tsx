import type { ChangeEvent } from 'react';
import type { RuntimeConfig } from '../domain/config';

export interface ConfigMessage {
  kind: 'success' | 'error';
  text: string;
}

interface ConfigPanelProps {
  config: RuntimeConfig;
  message: ConfigMessage | null;
  onTaxonomyFile: (file: File) => void;
  onEntitiesFile: (file: File) => void;
  onReset: () => void;
}

function onFileChange(handler: (file: File) => void) {
  return (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    event.target.value = '';
    if (file) handler(file);
  };
}

export function ConfigPanel({ config, message, onTaxonomyFile, onEntitiesFile, onReset }: ConfigPanelProps) {
  const entityCount = config.entities.length;

  return (
    <section className="card" aria-labelledby="config-heading">
      <h2 id="config-heading">Configuration</h2>
      <p className="muted">These settings are sent with every analysis.</p>

      <h3>Taxonomy</h3>
      <ul className="chip-list" aria-label={`Active taxonomy: ${config.taxonomy.length} labels`}>
        {config.taxonomy.map((label) => (
          <li key={label} className="chip chip-neutral">
            {label}
          </li>
        ))}
      </ul>
      <div className="field">
        <label htmlFor="taxonomy-file">Replace taxonomy</label>
        <p className="hint">A JSON array of strings, or a .txt file with one label per line.</p>
        <input
          id="taxonomy-file"
          type="file"
          accept=".json,.txt,application/json,text/plain"
          onChange={onFileChange(onTaxonomyFile)}
        />
      </div>

      <h3>Entities</h3>
      <p aria-live="polite">
        {`${entityCount.toLocaleString('en-US')} ${entityCount === 1 ? 'entity' : 'entities'} loaded`}
      </p>
      <div className="field">
        <label htmlFor="entities-file">Replace entities</label>
        <p className="hint">A CSV file with the headers id,name,type.</p>
        <input
          id="entities-file"
          type="file"
          accept=".csv,text/csv"
          onChange={onFileChange(onEntitiesFile)}
        />
      </div>

      <div className="actions">
        <button type="button" className="button-secondary" onClick={onReset}>
          Restore sample configuration
        </button>
      </div>

      <p
        className={message?.kind === 'error' ? 'field-error' : 'status-success'}
        role={message?.kind === 'error' ? 'alert' : 'status'}
      >
        {message?.text ?? ''}
      </p>
    </section>
  );
}
