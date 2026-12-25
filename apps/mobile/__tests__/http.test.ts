import { cleanPairCode } from '../src/features/pairing/pairCode';
import { extractTasks, HttpError, listTasks, pair, transcribe } from '../src/services/http';
import { authHeader } from '../src/services/credentials';
import { task } from './helpers/fixtures';

describe('pairing helpers', () => {
  it('cleans typed codes', () => {
    expect(cleanPairCode(' ab12-cd34 ')).toBe('AB12CD34');
  });
  it('builds the device bearer header', () => {
    expect(authHeader({ deviceId: 'dev1', secret: 's3cr3t' })).toBe('Bearer dev1.s3cr3t');
  });
  it('POSTs {code, device_name} to /v1/pair without auth', async () => {
    const fetchImpl = jest.fn(async () =>
      new Response(JSON.stringify({ device_id: 'd', device_secret: 's', agent_name: 'PC' }), { status: 200 }),
    );
    const r = await pair('https://pc.ts.net', 'AB12CD34', 'Pixel', fetchImpl);
    expect(r).toEqual({ device_id: 'd', device_secret: 's', agent_name: 'PC' });
    const [url, init] = fetchImpl.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe('https://pc.ts.net/v1/pair');
    expect(JSON.parse(init.body as string)).toEqual({ code: 'AB12CD34', device_name: 'Pixel' });
    expect((init.headers as Record<string, string>).Authorization).toBeUndefined();
  });
  it('surfaces PAIRING_FAILED from an error event body', async () => {
    const fetchImpl = jest.fn(async () =>
      new Response(JSON.stringify({ type: 'error', payload: { code: 'PAIRING_FAILED', message: 'bad code' } }), {
        status: 401,
      }),
    );
    await expect(pair('https://pc.ts.net', 'AB12CD34', 'Pixel', fetchImpl)).rejects.toMatchObject({
      status: 401,
      code: 'PAIRING_FAILED',
    });
  });
});

describe('transcribe', () => {
  const opts = { baseUrl: 'https://pc.ts.net', authorization: 'Bearer d.s' };
  it('uploads raw audio/mp4 with the device credential', async () => {
    const upload = jest.fn(async () => ({ status: 200, body: JSON.stringify({ text: 'থামো', language: 'bn' }) }));
    const r = await transcribe(opts, 'file:///rec.m4a', 1234, upload);
    expect(r).toEqual({ text: 'থামো', language: 'bn' });
    expect(upload).toHaveBeenCalledWith('https://pc.ts.net/v1/transcribe', 'file:///rec.m4a', {
      'Content-Type': 'audio/mp4',
      Accept: 'application/json',
      Authorization: 'Bearer d.s',
    });
  });
  it('refuses recordings over 4 MB before uploading', async () => {
    const upload = jest.fn();
    await expect(transcribe(opts, 'file:///x', 5 * 1024 * 1024, upload)).rejects.toBeInstanceOf(HttpError);
    expect(upload).not.toHaveBeenCalled();
  });
  it('maps agent errors', async () => {
    const upload = jest.fn(async () => ({
      status: 415,
      body: JSON.stringify({ payload: { code: 'UNSUPPORTED_MEDIA', message: 'nope' } }),
    }));
    await expect(transcribe(opts, 'file:///x', 10, upload)).rejects.toMatchObject({ code: 'UNSUPPORTED_MEDIA' });
  });
});

describe('extractTasks', () => {
  it('accepts {tasks}, bare arrays and event envelopes', () => {
    const t = task();
    expect(extractTasks({ tasks: [t] })).toEqual([t]);
    expect(extractTasks([t])).toEqual([t]);
    expect(extractTasks({ type: 'status', payload: { tasks: [t] } })).toEqual([t]);
    expect(extractTasks(null)).toEqual([]);
  });
});

describe('an answer that breaks off', () => {
  afterEach(() => jest.useRealTimers());

  it('does not keep the app waiting for ever', async () => {
    jest.useFakeTimers();
    // The first half arrives, then nothing more, as when the PC goes to sleep.
    const half = (_u: string, init?: RequestInit) =>
      Promise.resolve(
        new Response(
          new ReadableStream({
            start(c) {
              c.enqueue(new TextEncoder().encode('{"tasks": ['));
              init?.signal?.addEventListener('abort', () => c.error(new Error('Aborted')));
            },
          }),
        ),
      );
    const seen = jest.fn();
    listTasks({ baseUrl: 'https://pc.ts.net', fetchImpl: half }).catch(seen);
    await jest.advanceTimersByTimeAsync(30_000);
    expect(seen).toHaveBeenCalledWith(expect.objectContaining({ code: 'TIMEOUT' }));
  });
});
