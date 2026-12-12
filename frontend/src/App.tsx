import { useRef, useState } from 'react';
import { analyzeEmail, suggestReply, toUserMessage } from './api/client';
import type { AnalyzeRequest, AnalyzeResponse, ReplyDraft, Tone } from './api/types';
import { ConfigPanel, type ConfigMessage } from './components/ConfigPanel';
import { EmailInput } from './components/EmailInput';
import { ReplyPanel, type StatusMessage } from './components/ReplyPanel';
import { ResultsView } from './components/ResultsView';
import { ToneSelect } from './components/ToneSelect';
import { DEFAULT_TONE, defaultConfig, type RuntimeConfig } from './domain/config';
import { validateEmailText, validateEmailUpload } from './domain/email';
import { parseEntitiesCsv } from './domain/entities';
import { codePointLength } from './domain/limits';
import { parseTaxonomyFile } from './domain/taxonomy';

interface Analysis {
  /** The exact email text that was analyzed. Snippets and regeneration use this, not the editor. */
  email: string;
  result: AnalyzeResponse;
}

const CLIPBOARD_UNAVAILABLE = 'Copy is not available in this browser. Select the reply text and copy it manually.';
const COPY_FAILED = 'Could not copy the reply. Select the text and copy it manually.';

async function readFileText(file: File): Promise<string | null> {
  try {
    return await file.text();
  } catch {
    return null;
  }
}

export default function App() {
  const [emailText, setEmailText] = useState('');
  const [emailError, setEmailError] = useState<string | null>(null);

  const [config, setConfig] = useState<RuntimeConfig>(defaultConfig);
  const [configMessage, setConfigMessage] = useState<ConfigMessage | null>(null);

  const [tone, setTone] = useState<Tone>(DEFAULT_TONE);

  const [analysis, setAnalysis] = useState<Analysis | null>(null);
  const [analyzing, setAnalyzing] = useState(false);
  const [analyzeError, setAnalyzeError] = useState<string | null>(null);

  const [regenerating, setRegenerating] = useState(false);
  const [replyError, setReplyError] = useState<string | null>(null);
  const [copyMessage, setCopyMessage] = useState<StatusMessage | null>(null);

  // Incremented by each analysis. Responses from an older analysis are discarded.
  const runRef = useRef(0);

  async function handleEmailFile(file: File) {
    const uploadError = validateEmailUpload(file);
    if (uploadError) {
      setEmailError(uploadError);
      return;
    }
    const text = await readFileText(file);
    if (text === null) {
      setEmailError('Could not read the file. Try again or paste the email instead.');
      return;
    }
    // Stored as read, without trimming or normalizing, so the analyzed text matches the file.
    setEmailText(text);
    setEmailError(validateEmailText(text));
  }

  async function handleTaxonomyFile(file: File) {
    const text = await readFileText(file);
    if (text === null) {
      setConfigMessage({ kind: 'error', text: 'Could not read the taxonomy file.' });
      return;
    }
    const result = parseTaxonomyFile(file.name, text);
    if (!result.ok) {
      setConfigMessage({ kind: 'error', text: result.error });
      return;
    }
    setConfig((current) => ({ ...current, taxonomy: result.value }));
    setConfigMessage({
      kind: 'success',
      text: `Taxonomy replaced with ${result.value.length} ${result.value.length === 1 ? 'label' : 'labels'}.`,
    });
  }

  async function handleEntitiesFile(file: File) {
    const text = await readFileText(file);
    if (text === null) {
      setConfigMessage({ kind: 'error', text: 'Could not read the entities file.' });
      return;
    }
    const result = parseEntitiesCsv(text);
    if (!result.ok) {
      setConfigMessage({ kind: 'error', text: result.error });
      return;
    }
    setConfig((current) => ({ ...current, entities: result.value }));
    setConfigMessage({
      kind: 'success',
      text: `Entities replaced with ${result.value.length} ${result.value.length === 1 ? 'entity' : 'entities'}.`,
    });
  }

  function handleResetConfig() {
    setConfig(defaultConfig());
    setConfigMessage({ kind: 'success', text: 'Sample taxonomy and entities restored.' });
  }

  async function handleAnalyze() {
    const validationError = validateEmailText(emailText);
    if (validationError) {
      setEmailError(validationError);
      return;
    }
    setEmailError(null);

    const run = ++runRef.current;
    const analyzedEmail = emailText;
    const request: AnalyzeRequest = {
      emailText: analyzedEmail,
      tone,
      taxonomy: config.taxonomy,
      entities: config.entities.map((entity) => ({ id: entity.id, name: entity.name, type: entity.type })),
    };

    setAnalyzing(true);
    setAnalyzeError(null);
    setReplyError(null);
    setCopyMessage(null);
    setRegenerating(false);
    try {
      const result = await analyzeEmail(request);
      if (run !== runRef.current) return;
      setAnalysis({ email: analyzedEmail, result });
    } catch (error) {
      if (run !== runRef.current) return;
      setAnalysis(null);
      setAnalyzeError(toUserMessage(error));
    } finally {
      if (run === runRef.current) setAnalyzing(false);
    }
  }

  async function handleRegenerate() {
    if (!analysis) return;
    const run = runRef.current;
    const { email } = analysis;
    const requestedTone = tone;

    setRegenerating(true);
    setReplyError(null);
    setCopyMessage(null);
    try {
      const response = await suggestReply({ emailText: email, tone: requestedTone, hints: [] });
      if (run !== runRef.current) return;
      // Only the reply changes. Classification, entities and actions are left alone.
      setAnalysis((current) =>
        current && current.email === email
          ? { ...current, result: { ...current.result, reply: { tone: requestedTone, text: response.text } } }
          : current,
      );
    } catch (error) {
      if (run !== runRef.current) return;
      setReplyError(toUserMessage(error));
    } finally {
      if (run === runRef.current) setRegenerating(false);
    }
  }

  async function handleCopy(reply: ReplyDraft) {
    if (typeof navigator.clipboard?.writeText !== 'function') {
      setCopyMessage({ kind: 'error', text: CLIPBOARD_UNAVAILABLE });
      return;
    }
    try {
      await navigator.clipboard.writeText(reply.text);
      setCopyMessage({ kind: 'success', text: 'Reply copied to the clipboard.' });
    } catch {
      setCopyMessage({ kind: 'error', text: COPY_FAILED });
    }
  }

  return (
    <div className="app">
      <header className="app-header">
        <div className="app-header-inner">
          <h1>SigMint</h1>
          <p>AI email assistant</p>
        </div>
      </header>

      <main className="layout">
        <div className="column-main">
          <section className="card" aria-labelledby="analyze-heading">
            <h2 id="analyze-heading">Analyze an email</h2>
            <EmailInput
              value={emailText}
              characterCount={codePointLength(emailText)}
              error={emailError}
              onChange={(value) => {
                setEmailText(value);
                setEmailError(null);
              }}
              onFileSelect={handleEmailFile}
            />

            <div className="toolbar">
              <ToneSelect value={tone} onChange={setTone} />
              <button type="button" className="button-primary" onClick={handleAnalyze} disabled={analyzing}>
                {analyzing ? 'Analyzing…' : 'Analyze email'}
              </button>
            </div>

            <p className="status" role="status" aria-live="polite">
              {analyzing ? 'Analyzing email. This can take a few seconds.' : ''}
            </p>
            {analyzeError ? (
              <p className="field-error" role="alert">
                {analyzeError}
              </p>
            ) : null}
          </section>

          {analysis ? (
            <>
              <ResultsView email={analysis.email} result={analysis.result} />
              <ReplyPanel
                reply={analysis.result.reply}
                regenerating={regenerating}
                error={replyError}
                copyMessage={copyMessage}
                onRegenerate={handleRegenerate}
                onCopy={() => handleCopy(analysis.result.reply)}
              />
            </>
          ) : null}
        </div>

        <aside className="column-side">
          <ConfigPanel
            config={config}
            message={configMessage}
            onTaxonomyFile={handleTaxonomyFile}
            onEntitiesFile={handleEntitiesFile}
            onReset={handleResetConfig}
          />
        </aside>
      </main>

      <footer className="app-footer">
        <p>
          Email text is sent to the configured analysis service. This demo does not save it, but the selected AI provider
          may handle it under its own data policy.
        </p>
      </footer>
    </div>
  );
}
