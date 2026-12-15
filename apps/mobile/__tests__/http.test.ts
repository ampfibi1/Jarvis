import { cleanPairCode } from '../src/features/pairing/PairForm';
import { extractTasks, HttpError, pair, transcribe } from '../src/services/http';
import { authHeader } from '../src/services/credentials';
import { normalizeBaseUrl } from '../src/services/url';
import { task } from './helpers/fixtures';

describe('normalizeBaseUrl', () => {
  it('accepts https Tailscale names and adds https:// when missing', () => {
    expect(normalizeBaseUrl('https://pc.tailnet.ts.net/', false)).toBe('https://pc.tailnet.ts.net');
    expect(normalizeBaseUrl('pc.tailnet.ts.net', false)).toBe('https://pc.tailnet.ts.net');
  });
  it('refuses plain http in release builds', () => {
    expect(() => normalizeBaseUrl('http://pc.tailnet.ts.net', false)).toThrow(/https/);
    expect(() => normalizeBaseUrl('http://10.0.2.2:8765', false)).toThrow();
  });
  it('allows http only to the emulator host / loopback in dev', () => {
    expect(normalizeBaseUrl('http://10.0.2.2:8765', true)).toBe('http://10.0.2.2:8765');
    expect(() => normalizeBaseUrl('http://192.168.1.5:8765', true)).toThrow();
  });
  it('rejects credentials in the URL and other schemes', () => {
    expect(() => normalizeBaseUrl('https://u:p@pc.ts.net', false)).toThrow();
    expect(() => normalizeBaseUrl('ws://pc.ts.net', false)).toThrow();
  });
});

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
