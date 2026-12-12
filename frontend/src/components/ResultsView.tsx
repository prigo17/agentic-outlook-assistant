import type { AnalyzeResponse, EntityMatch } from '../api/types';
import { buildSnippet } from '../domain/email';

interface ResultsViewProps {
  email: string;
  result: AnalyzeResponse;
}

function formatPercent(value: number): string {
  if (!Number.isFinite(value)) return '—';
  return `${Math.round(Math.min(Math.max(value, 0), 1) * 100)}%`;
}

function ContextSnippet({ email, match }: { email: string; match: EntityMatch }) {
  const snippet = buildSnippet(email, match.start, match.end);
  if (!snippet) {
    return <span className="muted">Context unavailable</span>;
  }
  return (
    <span className="snippet">
      {snippet.leading ? '… ' : null}
      {snippet.before}
      <mark>{snippet.match}</mark>
      {snippet.after}
      {snippet.trailing ? ' …' : null}
    </span>
  );
}

export function ResultsView({ email, result }: ResultsViewProps) {
  const { classification, entities, actions } = result;

  return (
    <section className="card" aria-labelledby="results-heading">
      <h2 id="results-heading">Results</h2>

      <section className="result-block" aria-labelledby="classification-heading">
        <h3 id="classification-heading">Classification</h3>
        {classification.labels.length === 0 ? (
          <p className="empty-state">No classification labels matched this email.</p>
        ) : (
          <ul className="chip-list" aria-label="Matched classification labels">
            {classification.labels.map((label) => (
              <li key={label} className="chip chip-accent">
                <span>{label}</span>
                <span className="chip-score">{formatPercent(classification.scores[label])}</span>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="result-block" aria-labelledby="entities-heading">
        <h3 id="entities-heading">Entities</h3>
        {entities.length === 0 ? (
          <p className="empty-state">No catalog entities were found in this email.</p>
        ) : (
          <div className="table-wrap" role="region" aria-label="Entities table, scrollable" tabIndex={0}>
            <table className="results-table entity-results-table">
              <thead>
                <tr>
                  <th scope="col">Matched text</th>
                  <th scope="col">Type</th>
                  <th scope="col">ID</th>
                  <th scope="col">Context</th>
                </tr>
              </thead>
              <tbody>
                {entities.map((entity, index) => (
                  <tr key={`${entity.id}-${entity.start}-${index}`}>
                    <td className="table-cell-nowrap">{entity.match}</td>
                    <td className="table-cell-nowrap">{entity.type}</td>
                    <td className="table-cell-nowrap">
                      <code>{entity.id}</code>
                    </td>
                    <td className="table-cell-content">
                      <ContextSnippet email={email} match={entity} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="result-block" aria-labelledby="actions-heading">
        <h3 id="actions-heading">Action items</h3>
        {actions.length === 0 ? (
          <p className="empty-state">No action items were found in this email.</p>
        ) : (
          <div className="table-wrap" role="region" aria-label="Action items table, scrollable" tabIndex={0}>
            <table className="results-table action-results-table">
              <thead>
                <tr>
                  <th scope="col">Actor</th>
                  <th scope="col">Action</th>
                  <th scope="col">Date</th>
                  <th scope="col">Confidence</th>
                </tr>
              </thead>
              <tbody>
                {actions.map((action, index) => (
                  <tr key={`${action.actor}-${index}`}>
                    <td className="table-cell-nowrap">{action.actor}</td>
                    <td className="table-cell-content">{action.action}</td>
                    <td className="table-cell-nowrap">{action.when ?? 'Not specified'}</td>
                    <td className="table-cell-nowrap">{formatPercent(action.confidence)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </section>
  );
}
