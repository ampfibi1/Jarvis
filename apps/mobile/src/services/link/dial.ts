import { getRandomBytes } from 'expo-crypto';
import { Platform } from 'react-native';

import { Channel } from './channel';
import { Initiator, KEY_LEN } from './noise';
import { keyBytes, type LinkTarget } from './target';

/** The part of a WebSocket that is used here, so that tests can give their own. */
export interface RawSocket {
  binaryType: string;
  send(data: Uint8Array): void;
  close(code?: number, reason?: string): void;
  onopen: (() => void) | null;
  onmessage: ((ev: { data?: unknown }) => void) | null;
  onerror: ((ev: unknown) => void) | null;
  onclose: ((ev: unknown) => void) | null;
}

export interface DialDeps {
  open: (url: string) => RawSocket;
  random: (n: number) => Uint8Array;
}

const deps: DialDeps = {
  open: (url) => new WebSocket(url) as unknown as RawSocket,
  random: getRandomBytes,
};

export type Route = 'direct' | 'relay';

/** A sealed connection to the PC: whole messages in both directions. */
export interface Line {
  route: Route;
  send(message: Uint8Array): void;
  close(): void;
  onmessage: ((message: Uint8Array) => void) | null;
  onclose: (() => void) | null;
}

/** How long the home network may answer before the relay is asked as well. */
export const DIRECT_FIRST_MS = 350;

/** `Platform.OS`: a page from https:// may not open a plain ws:// connection. */
export function addresses(t: LinkTarget, os: string = Platform.OS): { url: string; route: Route }[] {
  const direct = os === 'web' ? [] : t.direct.map((a) => ({ url: `ws://${a}/link`, route: 'direct' as const }));
  if (!t.relay || !t.room) return direct;
  const relay = { url: `ws${t.relay.slice('http'.length)}/v1/phone/${t.room}`, route: 'relay' as const };
  return [...direct, relay];
}

/** One address: connect, and make sure that the PC with the right key answers. */
function connect(url: string, route: Route, key: Uint8Array, d: DialDeps): { line: Promise<Line>; cancel: () => void } {
  const raw = d.open(url);
  raw.binaryType = 'arraybuffer';
  const line = new Promise<Line>((resolve, reject) => {
    const start = new Initiator(key, d.random(KEY_LEN));
    let channel: Channel | null = null;
    const it: Line = {
      route,
      onmessage: null,
      onclose: null,
      send: (message) => {
        if (!channel) throw new Error('not connected');
        for (const piece of channel.seal(message)) raw.send(piece);
      },
      close: () => raw.close(1000),
    };
    const fail = () => {
      raw.onmessage = raw.onclose = raw.onerror = null;
      raw.close();
      reject(new Error('no connection'));
      it.onclose?.();
    };
    raw.onopen = () => raw.send(start.hello);
    raw.onerror = () => undefined; // onclose follows
    raw.onclose = fail;
    raw.onmessage = (ev) => {
      try {
        if (!(ev.data instanceof ArrayBuffer)) throw new Error('not sealed');
        const data = new Uint8Array(ev.data);
        if (!channel) {
          channel = new Channel(start.finish(data));
          resolve(it);
          return;
        }
        const message = channel.open(data);
        if (message) it.onmessage?.(message);
      } catch {
        fail(); // not our PC, or somebody changed it on the way
      }
    };
  });
  return { line, cancel: () => raw.close() };
}

/** Try the home network first and the relay a moment later; the first that answers is used. */
export function dial(t: LinkTarget, d: DialDeps = deps): { line: Promise<Line>; cancel: () => void } {
  const key = keyBytes(t.key);
  const tries: { cancel: () => void }[] = [];
  let timer: ReturnType<typeof setTimeout> | null = null;
  let over = false;
  const line = new Promise<Line>((resolve, reject) => {
    const all = addresses(t);
    let left = all.length;
    const waiting = all.filter((a) => a.route === 'relay');
    const begin = ({ url, route }: { url: string; route: Route }) => {
      const attempt = connect(url, route, key, d);
      tries.push(attempt);
      attempt.line.then(
        (l) => {
          if (over) {
            l.close();
            return;
          }
          over = true;
          if (timer) clearTimeout(timer);
          for (const other of tries) if (other !== attempt) other.cancel();
          resolve(l);
        },
        () => {
          left -= 1;
          if (left === 0) reject(new Error('no connection'));
          else if (left === waiting.length && !over) askRelay();
        },
      );
    };
    const askRelay = () => {
      if (timer) clearTimeout(timer);
      timer = null;
      for (const a of waiting.splice(0)) begin(a);
    };
    if (!left) reject(new Error('no address'));
    const direct = all.filter((a) => a.route === 'direct');
    for (const a of direct) begin(a);
    if (!direct.length) askRelay();
    else if (waiting.length) timer = setTimeout(askRelay, DIRECT_FIRST_MS);
  });
  return {
    line,
    cancel: () => {
      over = true;
      if (timer) clearTimeout(timer);
      for (const a of tries) a.cancel();
    },
  };
}
