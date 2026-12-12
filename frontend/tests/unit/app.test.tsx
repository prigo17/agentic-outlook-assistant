import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import App from '../../src/App';
import type { AnalyzeRequest, ReplySuggestRequest } from '../../src/api/types';
import { DEFAULT_ENTITIES, DEFAULT_TAXONOMY } from '../../src/domain/config';
import { SAMPLE_EMAIL, SAMPLE_REPLY_AFTER_REGENERATE, sampleAnalyzeResponse } from '../fixtures/sample';

const ANALYZE_URL = 'http://localhost:4000/analyze';
const REPLY_URL = 'http://localhost:4000/reply/suggest';

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
}

/** Routes fetch by URL. Any call to an unexpected URL fails the test loudly. */
function stubApi(handlers: {
  analyze?: () => Promise<Response>;
  reply?: () => Promise<Response>;
}) {
  const fetchMock = vi.fn(async (url: string, _init: RequestInit) => {
    if (url === ANALYZE_URL && handlers.analyze) return handlers.analyze();
    if (url === REPLY_URL && handlers.reply) return handlers.reply();
    throw new Error(`unexpected request to ${url}`);
  });
  vi.stubGlobal('fetch', fetchMock);
  return fetchMock;
}

function bodyOf(fetchMock: ReturnType<typeof stubApi>, index: number): unknown {
  const init = fetchMock.mock.calls[index][1] as RequestInit;
  return JSON.parse(String(init.body));
}

function urlsCalled(fetchMock: ReturnType<typeof stubApi>): string[] {
  return fetchMock.mock.calls.map((call) => call[0]);
}

async function pasteEmail(user: ReturnType<typeof userEvent.setup>, text = SAMPLE_EMAIL) {
  const textarea = screen.getByLabelText('Email text');
  await user.click(textarea);
  await user.paste(text);
}

async function analyze(user: ReturnType<typeof userEvent.setup>) {
  await user.click(screen.getByRole('button', { name: 'Analyze email' }));
  await screen.findByRole('heading', { name: 'Results' });
}

function rowContaining(scope: HTMLElement, text: string): HTMLElement {
  const row = within(scope)
    .getAllByRole('row')
    .find((candidate) => candidate.textContent?.includes(text));
  if (!row) throw new Error(`no table row contains ${text}`);
  return row;
}

function overrideClipboard(writeText: ReturnType<typeof vi.fn>) {
  Object.defineProperty(navigator, 'clipboard', {
    value: { writeText },
    configurable: true,
  });
}

describe('privacy disclosure', () => {
  it('states that email text goes to the configured analysis service and the AI provider policy applies', () => {
    render(<App />);

    expect(
      screen.getByText(
        'Email text is sent to the configured analysis service. This demo does not save it, but the selected AI provider may handle it under its own data policy.',
      ),
    ).toBeVisible();
  });
});

describe('configuration panel', () => {
  it('shows the sample taxonomy as chips and the active entity count', () => {
    render(<App />);

    const taxonomy = screen.getByRole('list', { name: /Active taxonomy: 5 labels/ });
    for (const label of DEFAULT_TAXONOMY) {
      expect(within(taxonomy).getByText(label)).toBeInTheDocument();
    }
    expect(screen.getByText(`${DEFAULT_ENTITIES.length} entities loaded`)).toBeInTheDocument();
  });

  it('replaces the taxonomy from a JSON file and sends it with the next analysis', async () => {
    const user = userEvent.setup();
    const fetchMock = stubApi({ analyze: async () => jsonResponse(sampleAnalyzeResponse()) });
    render(<App />);

    const file = new File(['["ALPHA_ONE","BETA"]'], 'taxonomy.json', { type: 'application/json' });
    await user.upload(screen.getByLabelText('Replace taxonomy'), file);

    expect(await screen.findByText('Taxonomy replaced with 2 labels.')).toBeInTheDocument();
    expect(screen.getByRole('list', { name: /Active taxonomy: 2 labels/ })).toBeInTheDocument();

    await pasteEmail(user);
    await analyze(user);
    expect((bodyOf(fetchMock, 0) as AnalyzeRequest).taxonomy).toEqual(['ALPHA_ONE', 'BETA']);
  });

  it('replaces the taxonomy from a text file with one label per line', async () => {
    const user = userEvent.setup();
    render(<App />);

    const file = new File(['SALES\nBUG\n'], 'labels.txt', { type: 'text/plain' });
    await user.upload(screen.getByLabelText('Replace taxonomy'), file);

    expect(await screen.findByText('Taxonomy replaced with 2 labels.')).toBeInTheDocument();
    const list = screen.getByRole('list', { name: /Active taxonomy/ });
    expect(within(list).getByText('SALES')).toBeInTheDocument();
    expect(within(list).getByText('BUG')).toBeInTheDocument();
  });

  it('rejects an invalid taxonomy and keeps the current one', async () => {
    const user = userEvent.setup();
    render(<App />);

    await user.upload(screen.getByLabelText('Replace taxonomy'), new File(['billing'], 'labels.txt'));

    expect(await screen.findByRole('alert')).toHaveTextContent(/Label 1 is invalid/);
    expect(screen.getByRole('list', { name: /Active taxonomy: 5 labels/ })).toBeInTheDocument();
  });

  it('replaces the entities from a CSV file and updates the count', async () => {
    const user = userEvent.setup();
    render(<App />);

    const csv = 'id,name,type\nACC-9,Globex,Account\nPERSON-9,Sam Rivera,Person\n';
    await user.upload(screen.getByLabelText('Replace entities'), new File([csv], 'entities.csv', { type: 'text/csv' }));

    expect(await screen.findByText('Entities replaced with 2 entities.')).toBeInTheDocument();
    expect(screen.getByText('2 entities loaded')).toBeInTheDocument();
  });

  it('rejects a CSV with duplicate names and keeps the current catalog', async () => {
    const user = userEvent.setup();
    render(<App />);

    const csv = 'id,name,type\nA,Globex,Account\nB,GLOBEX,Account\n';
    await user.upload(screen.getByLabelText('Replace entities'), new File([csv], 'entities.csv'));

    expect(await screen.findByRole('alert')).toHaveTextContent('Row 2: the name duplicates an earlier entity');
    expect(screen.getByText(`${DEFAULT_ENTITIES.length} entities loaded`)).toBeInTheDocument();
  });

  it('restores the sample configuration', async () => {
    const user = userEvent.setup();
    render(<App />);

    await user.upload(screen.getByLabelText('Replace entities'), new File(['id,name,type\nA,Only,Thing'], 'e.csv'));
    expect(await screen.findByText('1 entity loaded')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Restore sample configuration' }));
    expect(screen.getByText(`${DEFAULT_ENTITIES.length} entities loaded`)).toBeInTheDocument();
  });
});

describe('email input', () => {
  it('sends an uploaded email exactly as read, including CRLF line endings and spacing', async () => {
    const user = userEvent.setup();
    const fetchMock = stubApi({ analyze: async () => jsonResponse(sampleAnalyzeResponse()) });
    render(<App />);
    // Browsers normalise CRLF inside a textarea's DOM value, so the check is on the request body.
    const raw = 'Subject: Hello  \r\n\r\n  Indented line.\r\n';

    await user.upload(screen.getByLabelText('Upload .txt or .eml'), new File([raw], 'mail.eml', { type: 'message/rfc822' }));
    await waitFor(() => expect(screen.getByLabelText('Email text')).not.toHaveValue(''));

    await analyze(user);
    expect((bodyOf(fetchMock, 0) as AnalyzeRequest).emailText).toBe(raw);
  });

  it('rejects an unsupported upload type without changing the email', async () => {
    render(<App />);
    const input = screen.getByLabelText('Upload .txt or .eml');

    fireEvent.change(input, { target: { files: [new File(['%PDF'], 'mail.pdf', { type: 'application/pdf' })] } });

    expect(await screen.findByRole('alert')).toHaveTextContent('Upload a .txt or .eml file.');
    expect(screen.getByLabelText('Email text')).toHaveValue('');
  });

  it('blocks blank input before calling the API', async () => {
    const user = userEvent.setup();
    const fetchMock = stubApi({ analyze: async () => jsonResponse(sampleAnalyzeResponse()) });
    render(<App />);

    await user.type(screen.getByLabelText('Email text'), '   ');
    await user.click(screen.getByRole('button', { name: 'Analyze email' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('Paste or upload an email before analyzing.');
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it('blocks input over 20,000 characters before calling the API', async () => {
    const user = userEvent.setup();
    const fetchMock = stubApi({ analyze: async () => jsonResponse(sampleAnalyzeResponse()) });
    render(<App />);

    fireEvent.change(screen.getByLabelText('Email text'), { target: { value: 'a'.repeat(20_001) } });
    expect(screen.getByText('20,001 of 20,000 characters')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Analyze email' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('Email must be 20,000 characters or fewer.');
    expect(fetchMock).not.toHaveBeenCalled();
  });
});

describe('analysis', () => {
  it('POSTs the exact AnalyzeRequest with the selected tone and active configuration', async () => {
    const user = userEvent.setup();
    const fetchMock = stubApi({ analyze: async () => jsonResponse(sampleAnalyzeResponse()) });
    render(<App />);

    await pasteEmail(user);
    await user.selectOptions(screen.getByLabelText('Tone'), 'empathetic');
    await analyze(user);

    expect(urlsCalled(fetchMock)).toEqual([ANALYZE_URL]);
    expect(bodyOf(fetchMock, 0)).toEqual({
      emailText: SAMPLE_EMAIL,
      tone: 'empathetic',
      taxonomy: [...DEFAULT_TAXONOMY],
      entities: DEFAULT_ENTITIES.map((entity) => ({ ...entity })),
    });
  });

  it('disables the button and shows a loading state while the request is in flight', async () => {
    const user = userEvent.setup();
    let finish: (response: Response) => void = () => undefined;
    stubApi({
      analyze: () =>
        new Promise<Response>((resolve) => {
          finish = resolve;
        }),
    });
    render(<App />);
    await pasteEmail(user);

    await user.click(screen.getByRole('button', { name: 'Analyze email' }));

    const loading = screen.getByRole('button', { name: 'Analyzing…' });
    expect(loading).toBeDisabled();
    expect(screen.getByText(/Analyzing email\. This can take/)).toBeInTheDocument();

    finish(jsonResponse(sampleAnalyzeResponse()));
    expect(await screen.findByRole('heading', { name: 'Results' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Analyze email' })).toBeEnabled();
  });

  it('renders classification, entities with context, actions and the reply', async () => {
    const user = userEvent.setup();
    stubApi({ analyze: async () => jsonResponse(sampleAnalyzeResponse()) });
    render(<App />);
    await pasteEmail(user);
    await analyze(user);

    const labels = screen.getByRole('list', { name: 'Matched classification labels' });
    expect(within(labels).getByText('FEATURE_REQUEST')).toBeInTheDocument();
    expect(within(labels).getByText('89%')).toBeInTheDocument();
    expect(within(labels).getByText('BILLING')).toBeInTheDocument();
    expect(within(labels).getByText('71%')).toBeInTheDocument();

    const entityRegion = screen.getByRole('region', { name: 'Entities' });
    const acmeRow = rowContaining(entityRegion, 'ACC-001');
    expect(within(acmeRow).getByRole('cell', { name: 'Acme Corp' })).toBeInTheDocument();
    expect(within(acmeRow).getByText('Account')).toBeInTheDocument();
    expect(within(acmeRow).getByText('Acme Corp', { selector: 'mark' })).toBeInTheDocument();
    expect(within(acmeRow).getByText(/last week/, { selector: '.snippet' })).toBeInTheDocument();

    const actionRegion = screen.getByRole('region', { name: 'Action items' });
    const demoRow = rowContaining(actionRegion, 'Send a 30-minute demo of SignalDesk');
    expect(within(demoRow).getByText('2026-11-10')).toBeInTheDocument();
    expect(within(demoRow).getByText('82%')).toBeInTheDocument();
    const invoiceRow = rowContaining(actionRegion, 'Send an invoice copy to the billing team');
    expect(within(invoiceRow).getByText('Not specified')).toBeInTheDocument();

    expect(screen.getByRole('textbox', { name: 'Reply text (read-only)' })).toHaveValue(
      sampleAnalyzeResponse().reply.text,
    );
    expect(screen.getByRole('textbox', { name: 'Reply text (read-only)' })).toHaveAttribute('readonly');
  });

  it('shows empty-state text when nothing was found', async () => {
    const user = userEvent.setup();
    const empty = {
      ...sampleAnalyzeResponse(),
      classification: { labels: [], scores: {} },
      entities: [],
      actions: [],
    };
    stubApi({ analyze: async () => jsonResponse(empty) });
    render(<App />);
    await pasteEmail(user);
    await analyze(user);

    expect(screen.getByText('No classification labels matched this email.')).toBeInTheDocument();
    expect(screen.getByText('No catalog entities were found in this email.')).toBeInTheDocument();
    expect(screen.getByText('No action items were found in this email.')).toBeInTheDocument();
  });

  it('shows a safe message and no raw server output when analysis fails', async () => {
    const user = userEvent.setup();
    stubApi({
      analyze: async () => jsonResponse({ detail: { code: 'llm_unavailable' }, raw: 'PROVIDER-DUMP' }, 503),
    });
    render(<App />);
    await pasteEmail(user);
    await user.click(screen.getByRole('button', { name: 'Analyze email' }));

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'The language model is unavailable right now. Try again shortly.',
    );
    expect(screen.queryByText(/PROVIDER-DUMP/)).not.toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: 'Results' })).not.toBeInTheDocument();
  });
});

describe('reply controls', () => {
  it('regenerates only the reply: calls /reply/suggest, never /analyze again, and changes only the reply', async () => {
    const user = userEvent.setup();
    const fetchMock = stubApi({
      analyze: async () => jsonResponse(sampleAnalyzeResponse()),
      reply: async () => jsonResponse({ text: SAMPLE_REPLY_AFTER_REGENERATE }),
    });
    render(<App />);
    await pasteEmail(user);
    await analyze(user);

    await user.selectOptions(screen.getByLabelText('Tone'), 'concise');
    // Changing the selector alone must not change the draft that is already shown.
    expect(screen.getByText('Professional', { selector: 'strong' })).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Regenerate reply' }));

    await waitFor(() =>
      expect(screen.getByRole('textbox', { name: 'Reply text (read-only)' })).toHaveValue(SAMPLE_REPLY_AFTER_REGENERATE),
    );
    expect(screen.getByText('Concise', { selector: 'strong' })).toBeInTheDocument();

    expect(urlsCalled(fetchMock)).toEqual([ANALYZE_URL, REPLY_URL]);
    const replyBody: ReplySuggestRequest = { emailText: SAMPLE_EMAIL, tone: 'concise', hints: [] };
    expect(bodyOf(fetchMock, 1)).toEqual(replyBody);

    // Classification, entities and actions are untouched by regeneration.
    const expected = sampleAnalyzeResponse();
    expect(within(screen.getByRole('list', { name: 'Matched classification labels' })).getByText('89%')).toBeInTheDocument();
    expect(screen.getByRole('region', { name: 'Entities' })).toHaveTextContent('ACC-001');
    expect(screen.getByRole('region', { name: 'Action items' })).toHaveTextContent(expected.actions[0].action);
  });

  it('keeps the previous draft and shows a safe error when regeneration fails', async () => {
    const user = userEvent.setup();
    stubApi({
      analyze: async () => jsonResponse(sampleAnalyzeResponse()),
      reply: async () => new Response('internal trace', { status: 500 }),
    });
    render(<App />);
    await pasteEmail(user);
    await analyze(user);

    await user.click(screen.getByRole('button', { name: 'Regenerate reply' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('Something went wrong on the SigMint service.');
    expect(screen.queryByText(/internal trace/)).not.toBeInTheDocument();
    expect(screen.getByRole('textbox', { name: 'Reply text (read-only)' })).toHaveValue(
      sampleAnalyzeResponse().reply.text,
    );
  });

  it('copies the reply and announces success', async () => {
    const user = userEvent.setup();
    stubApi({ analyze: async () => jsonResponse(sampleAnalyzeResponse()) });
    render(<App />);
    await pasteEmail(user);
    await analyze(user);

    const writeText = vi.fn().mockResolvedValue(undefined);
    overrideClipboard(writeText);
    await user.click(screen.getByRole('button', { name: 'Copy reply' }));

    expect(writeText).toHaveBeenCalledWith(sampleAnalyzeResponse().reply.text);
    expect(await screen.findByText('Reply copied to the clipboard.')).toBeInTheDocument();
  });

  it('announces copy failure accessibly', async () => {
    const user = userEvent.setup();
    stubApi({ analyze: async () => jsonResponse(sampleAnalyzeResponse()) });
    render(<App />);
    await pasteEmail(user);
    await analyze(user);

    overrideClipboard(vi.fn().mockRejectedValue(new Error('denied')));
    await user.click(screen.getByRole('button', { name: 'Copy reply' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('Could not copy the reply.');
  });

  it('explains when the clipboard is unavailable', async () => {
    const user = userEvent.setup();
    stubApi({ analyze: async () => jsonResponse(sampleAnalyzeResponse()) });
    render(<App />);
    await pasteEmail(user);
    await analyze(user);

    overrideClipboard(undefined as unknown as ReturnType<typeof vi.fn>);
    await user.click(screen.getByRole('button', { name: 'Copy reply' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('Copy is not available in this browser.');
  });
});
