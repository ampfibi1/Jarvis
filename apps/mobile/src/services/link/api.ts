import type { SocketFactory, SocketLike } from '../agentClient';
import { pack, unpack } from './channel';
import { dial, type DialDeps, type Route } from './dial';
import { bytes } from './noise';
import type { LinkTarget } from './target';

/**
 * The PC's API over the built-in connection: the same requests as over https, so the
 * rest of the app does not know the difference. Every request is its own connection:
 * STOP never waits behind a recording or on a socket that is dead.
 */

/** Stands for the PC in addresses; the part before the path is not used. */
export const LINK_BASE = 'https://jarvis-pc';

const textOf = (b: Uint8Array) => new TextDecoder().decode(b);

/** Path of an address without the URL class, which differs between engines. */
const pathOf = (url: string) => url.replace(/^[a-z]+:\/\/[^/]+/, '');

export interface LinkInit {
  method?: string;
  headers?: Record<string, string>;
  body?: string | Uint8Array;
  signal?: AbortSignal | null;
}

export function linkRequest(
  t: LinkTarget,
  url: string,
  init: LinkInit = {},
  d?: DialDeps,
): Promise<{ status: number; body: Uint8Array }> {
  return new Promise((resolve, reject) => {
    const attempt = dial(t, d);
    const aborted = () => {
      attempt.cancel();
      reject(new Error('aborted'));
    };
    if (init.signal?.aborted) return aborted();
    init.signal?.addEventListener('abort', aborted);
    const done = () => init.signal?.removeEventListener('abort', aborted);
    attempt.line
      .then((line) => {
        line.onclose = () => {
          done();
          reject(new Error('connection closed'));
        };
        line.onmessage = (m) => {
          line.onclose = null;
          line.close();
          done();
          try {
            const { head, body } = unpack(m);
            resolve({ status: Number(head.status), body });
          } catch (e) {
            reject(e as Error);
          }
        };
        const body = typeof init.body === 'string' ? bytes(init.body) : init.body;
        line.send(pack({ method: init.method ?? 'GET', path: pathOf(url), headers: init.headers ?? {} }, body));
      })
      .catch((e: Error) => {
        done();
        reject(e);
      });
  });
}

/** Stands in for `fetch` in http.ts. */
export function linkFetch(t: LinkTarget, d?: DialDeps) {
  return async (url: string, init?: RequestInit): Promise<Response> => {
    const r = await linkRequest(t, url, init as LinkInit, d);
    return {
      ok: r.status >= 200 && r.status < 300,
      status: r.status,
      text: async () => textOf(r.body),
      json: async () => JSON.parse(textOf(r.body)) as unknown,
    } as Response;
  };
}

/** Stands in for the WebSocket of agentClient.ts. */
export function linkSocket(
  t: LinkTarget,
  connected?: (route: Route, about: Record<string, unknown>) => void,
  d?: DialDeps,
): SocketFactory {
  return (url, headers) => {
    const attempt = dial(t, d);
    let send: ((m: Uint8Array) => void) | null = null;
    let close = attempt.cancel;
    const s: SocketLike = {
      readyState: 0,
      onopen: null,
      onmessage: null,
      onerror: null,
      onclose: null,
      send: (data) => {
        if (!send) throw new Error('not connected');
        send(bytes(data));
      },
      close: () => {
        s.readyState = 3;
        close();
      },
    };
    const ended = () => {
      if (s.readyState === 3) return;
      s.readyState = 3;
      s.onclose?.({});
    };
    attempt.line.then((line) => {
      close = () => line.close();
      if (s.readyState === 3) return line.close();
      line.onclose = ended;
      line.onmessage = (m) => {
        if (s.readyState === 3) return; // closed here, but this was on its way already
        if (s.readyState === 1) {
          s.onmessage?.({ data: textOf(m) });
          return;
        }
        const { head } = unpack(m); // a broken answer ends the connection in dial.ts
        if (head.status !== 101) {
          line.close();
          return ended();
        }
        send = (x) => line.send(x);
        s.readyState = 1;
        connected?.(line.route, head);
        s.onopen?.();
      };
      line.send(pack({ method: 'WS', path: pathOf(url), headers }));
    }, ended);
    return s;
  };
}
