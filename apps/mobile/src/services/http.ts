import { t } from '../i18n/language';
import {
  LANGUAGE_RE,
  type Language,
  type PairResponse,
  type Routine,
  type Task,
  type TranscribeResponse,
} from '../protocol/types';
import { MAX_AUDIO_BYTES } from '../protocol/types';
import type { Simple } from '../features/voice/simple';

export class HttpError extends Error {
  readonly status: number;
  readonly code: string | null;
  constructor(status: number, code: string | null, message: string) {
    super(message);
    this.name = 'HttpError';
    this.status = status;
    this.code = code;
  }
}

type FetchLike = (input: string, init?: RequestInit) => Promise<Response>;

const TIMEOUT_MS = 20_000;

/** An answer that has arrived completely. */
interface Answer {
  ok: boolean;
  status: number;
  json: () => Promise<unknown>;
}

async function fetchWithTimeout(
  f: FetchLike,
  url: string,
  init: RequestInit,
  timeoutMs = TIMEOUT_MS,
): Promise<Answer> {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), timeoutMs);
  try {
    const res = await f(url, { ...init, signal: ctrl.signal });
    // Read here, as it can break off halfway: the time limit is for all of it.
    const body = await res.text();
    return { ok: res.ok, status: res.status, json: async () => JSON.parse(body) as unknown };
  } catch (e) {
    if (ctrl.signal.aborted) throw new HttpError(0, 'TIMEOUT', t('The PC did not answer in time.'));
    throw new HttpError(
      0,
      'NETWORK',
      t('Cannot reach the PC. Is it on, with JARVIS running and connected to the internet?'),
    );
  } finally {
    clearTimeout(timer);
  }
}

/**
 * Agent errors come back as an `error` event envelope ({payload:{code,message}});
 * tolerate a bare {code,message} or FastAPI {detail} too.
 */
async function toHttpError(res: Answer): Promise<HttpError> {
  let code: string | null = null;
  let message = `HTTP ${res.status}`;
  try {
    const body = (await res.json()) as Record<string, unknown>;
    const p = (body.payload ?? body) as Record<string, unknown>;
    if (typeof p.code === 'string') code = p.code;
    if (typeof p.message === 'string') message = p.message;
    else if (typeof body.detail === 'string') message = body.detail;
  } catch {
    /* non-JSON body */
  }
  return new HttpError(res.status, code, message);
}

export interface HttpClientOptions {
  baseUrl: string;
  /** `Bearer <device_id>.<secret>`; omitted for /v1/pair. */
  authorization?: string;
  fetchImpl?: FetchLike;
}

export async function pair(
  baseUrl: string,
  code: string,
  deviceName: string,
  fetchImpl: FetchLike = fetch,
): Promise<PairResponse> {
  const res = await fetchWithTimeout(fetchImpl, `${baseUrl}/v1/pair`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
    body: JSON.stringify({ code, device_name: deviceName }),
  });
  if (!res.ok) throw await toHttpError(res);
  const body = (await res.json()) as Partial<PairResponse>;
  if (typeof body.device_id !== 'string' || typeof body.device_secret !== 'string') {
    throw new HttpError(res.status, 'INVALID_RESPONSE', 'Unexpected pairing response');
  }
  return {
    device_id: body.device_id,
    device_secret: body.device_secret,
    agent_name: typeof body.agent_name === 'string' ? body.agent_name : 'JARVIS',
  };
}

/** True if the PC answers /v1/healthz (no credentials needed) within a few seconds. */
export async function checkReachable(baseUrl: string, fetchImpl: FetchLike = fetch): Promise<boolean> {
  try {
    const res = await fetchWithTimeout(fetchImpl, `${baseUrl}/v1/healthz`, { method: 'GET' }, 6_000);
    return res.ok;
  } catch {
    return false;
  }
}

/** GET /v1/tasks?limit=N. Accepts `{tasks:[...]}`, a bare array, or an event with payload.tasks. */
export async function listTasks(opts: HttpClientOptions, limit = 20): Promise<Task[]> {
  const f = opts.fetchImpl ?? fetch;
  const res = await fetchWithTimeout(f, `${opts.baseUrl}/v1/tasks?limit=${limit}`, {
    method: 'GET',
    headers: { Accept: 'application/json', Authorization: opts.authorization ?? '' },
  });
  if (!res.ok) throw await toHttpError(res);
  return extractTasks(await res.json());
}

/** GET /v1/routines. A PC older than 0.8 does not know them: then there are none. */
export async function listRoutines(opts: HttpClientOptions): Promise<Routine[]> {
  const f = opts.fetchImpl ?? fetch;
  const res = await fetchWithTimeout(f, `${opts.baseUrl}/v1/routines`, {
    method: 'GET',
    headers: { Accept: 'application/json', Authorization: opts.authorization ?? '' },
  });
  if (res.status === 404) return [];
  if (!res.ok) throw await toHttpError(res);
  const body = (await res.json()) as { routines?: unknown };
  return Array.isArray(body.routines) ? (body.routines as Routine[]) : [];
}

/** GET /v1/simple: what the PC does without its AI. Null for a PC older than 0.17. */
export async function getSimple(opts: HttpClientOptions): Promise<Simple | null> {
  const f = opts.fetchImpl ?? fetch;
  const res = await fetchWithTimeout(f, `${opts.baseUrl}/v1/simple`, {
    method: 'GET',
    headers: { Accept: 'application/json', Authorization: opts.authorization ?? '' },
  });
  if (res.status === 404) return null;
  if (!res.ok) throw await toHttpError(res);
  const { names, before, after, phrases } = (await res.json()) as Record<string, unknown>;
  const words = (x: unknown): x is string[] => Array.isArray(x) && x.every((w) => typeof w === 'string');
  return words(names) && words(before) && words(after) && words(phrases) ? { names, before, after, phrases } : null;
}

export function extractTasks(body: unknown): Task[] {
  if (Array.isArray(body)) return body as Task[];
  if (body && typeof body === 'object') {
    const o = body as Record<string, unknown>;
    if (Array.isArray(o.tasks)) return o.tasks as Task[];
    const p = o.payload as Record<string, unknown> | undefined;
    if (p && Array.isArray(p.tasks)) return p.tasks as Task[];
  }
  return [];
}

/** POST /v1/stop: the HTTP fallback for emergency stop when the socket is down. */
export async function httpStop(opts: HttpClientOptions): Promise<void> {
  const f = opts.fetchImpl ?? fetch;
  const res = await fetchWithTimeout(
    f,
    `${opts.baseUrl}/v1/stop`,
    { method: 'POST', headers: { Authorization: opts.authorization ?? '' } },
    8_000,
  );
  if (!res.ok) throw await toHttpError(res);
}

export const TRANSCRIBE_MIME = 'audio/mp4';

/** Uploader abstraction so the RN file upload can be swapped in tests. */
export type RawUploader = (
  url: string,
  fileUri: string,
  headers: Record<string, string>,
) => Promise<{ status: number; body: string }>;

/** The browser recorded another type; what else the header says stays. */
export function withType(headers: Record<string, string>, type: string): Record<string, string> {
  return { ...headers, 'Content-Type': type + (/;.*/.exec(headers['Content-Type'] ?? '')?.[0] ?? '') };
}

/**
 * POST /v1/transcribe with the raw m4a bytes as the body (Content-Type: audio/mp4).
 */
export async function transcribe(
  opts: HttpClientOptions,
  fileUri: string,
  fileSize: number | null,
  upload: RawUploader,
  expected: Language | null = null,
): Promise<TranscribeResponse> {
  if (fileSize !== null && fileSize > MAX_AUDIO_BYTES) {
    throw new HttpError(413, 'PAYLOAD_TOO_LARGE', t('Recording is larger than 4 MB'));
  }
  let r: { status: number; body: string };
  try {
    r = await upload(`${opts.baseUrl}/v1/transcribe`, fileUri, {
      // Beside the type, because a PC with an older JARVIS ignores it there.
      'Content-Type': expected ? `${TRANSCRIBE_MIME}; language=${expected}` : TRANSCRIBE_MIME,
      Accept: 'application/json',
      Authorization: opts.authorization ?? '',
    });
  } catch (e) {
    const why = e instanceof Error && e.message ? ` (${e.message.slice(0, 160)})` : '';
    throw new HttpError(0, 'NETWORK', t('Could not upload the recording to the PC') + why);
  }
  let body: Record<string, unknown> = {};
  try {
    body = JSON.parse(r.body) as Record<string, unknown>;
  } catch {
    /* ignore */
  }
  if (r.status < 200 || r.status >= 300) {
    const p = (body.payload ?? body) as Record<string, unknown>;
    throw new HttpError(
      r.status,
      typeof p.code === 'string' ? p.code : null,
      typeof p.message === 'string' ? p.message : t('Transcription failed (HTTP {n})', { n: r.status }),
    );
  }
  const lang = body.language;
  const language: Language = typeof lang === 'string' && LANGUAGE_RE.test(lang) ? lang : 'mixed';
  return { text: typeof body.text === 'string' ? body.text : '', language };
}
