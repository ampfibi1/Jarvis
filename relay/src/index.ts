import { DurableObject } from 'cloudflare:workers';

/**
 * The JARVIS relay on Cloudflare Workers. A room belongs to the PC that knows the
 * secret its name was made from. The relay passes sealed messages between that PC and
 * the phones in its room; it stores nothing and cannot read them. The same rules in
 * Python, with the tests: apps/desktop/src/jarvis_desktop/link/relay.py.
 *
 * Everything that is not under /v1/ is the browser version of JARVIS (see site.mjs) and
 * the files of app updates (app.mjs), which Cloudflare serves without running this code.
 * Only the question for the newest update comes here, for the headers of its answer.
 */
interface Env {
  ROOM: DurableObjectNamespace<Room>;
  ASSETS: Fetcher;
}

const OPEN = 1;
const DATA = 2;
const CLOSE = 3;
const HEAD = 5;
const MAX_PHONES = 16;
const MAX_MESSAGE = 65535;
const PATH = /^\/v1\/(host|phone)\/([A-Za-z0-9_-]{22})$/;
const HOST = 'host';

function frame(kind: number, phone: number, data?: ArrayBuffer): Uint8Array {
  const out = new Uint8Array(HEAD + (data?.byteLength ?? 0));
  out[0] = kind;
  new DataView(out.buffer).setUint32(1, phone);
  if (data) out.set(new Uint8Array(data), HEAD);
  return out;
}

/** 22 characters: the first half of the SHA-256 of the secret, base64url. */
async function roomOf(secret: string): Promise<string> {
  const hash = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(secret));
  return btoa(String.fromCharCode(...new Uint8Array(hash, 0, 16)))
    .replaceAll('+', '-')
    .replaceAll('/', '_')
    .replaceAll('=', '');
}

function shut(ws: WebSocket, code: number, reason: string): void {
  try {
    ws.close(code, reason);
  } catch {
    // It is gone already.
  }
}

/**
 * The newest small update for the Android app (the Expo Updates protocol, version 1). The
 * app sends an identifier too; it is neither read nor kept.
 */
async function appUpdate(request: Request, env: Env): Promise<Response> {
  const head = {
    'expo-protocol-version': '1',
    'expo-sfv-version': '0',
    'cache-control': 'private, max-age=0',
  };
  const nothing = () => new Response(null, { status: 204, headers: head });
  const runtime = request.headers.get('expo-runtime-version') ?? '';
  const known = request.method === 'GET' && request.headers.get('expo-platform') === 'android';
  if (!known || !/^\d{1,6}$/.test(runtime)) return new Response('not found', { status: 404 });
  const file = (name: string) =>
    env.ASSETS.fetch(new URL(`/app/android/${runtime}/${name}`, request.url).href);
  const [manifest, signature] = await Promise.all([file('manifest.json'), file('signature.txt')]);
  // For a file that is not there, the start page of the browser version comes.
  if (!manifest.ok || !manifest.headers.get('content-type')?.startsWith('application/json')) {
    return nothing();
  }
  const signed = (await signature.text()).trim();
  if (!/^[A-Za-z0-9+/]+=*$/.test(signed)) return nothing();
  return new Response(manifest.body, {
    headers: {
      ...head,
      'content-type': 'application/expo+json',
      'expo-signature': `sig="${signed}", keyid="main", alg="rsa-v1_5-sha256"`,
    },
  });
}

export default {
  async fetch(request: Request, env: Env): Promise<Response> {
    const { pathname } = new URL(request.url);
    if (pathname === '/app/update') return appUpdate(request, env);
    const found = PATH.exec(pathname);
    if (!found?.[1] || !found[2]) return new Response('not found', { status: 404 });
    if (request.headers.get('Upgrade')?.toLowerCase() !== 'websocket') {
      return new Response('WebSocket expected', { status: 426 });
    }
    if (found[1] === HOST) {
      // The name is a hash of the secret, so comparing it tells nothing about the secret.
      const secret = request.headers.get('Authorization')?.replace(/^Bearer /, '') ?? '';
      if ((await roomOf(secret)) !== found[2]) return new Response('not your room', { status: 403 });
    }
    return env.ROOM.getByName(found[2]).fetch(request);
  },
} satisfies ExportedHandler<Env>;

/** One PC and its phones. Sleeps between messages, so an idle PC costs nothing. */
export class Room extends DurableObject<Env> {
  async fetch(request: Request): Promise<Response> {
    const { 0: client, 1: server } = new WebSocketPair();
    const answer = () => new Response(null, { status: 101, webSocket: client });

    if (new URL(request.url).pathname.startsWith(`/v1/${HOST}/`)) {
      // The PC came back before its old connection was noticed as dead.
      for (const ws of this.ctx.getWebSockets()) shut(ws, 4409, 'connected again');
      this.ctx.acceptWebSocket(server, [HOST]);
      // Not from 0: a late goodbye of an old phone must not meet a new one.
      server.serializeAttachment({ last: crypto.getRandomValues(new Uint32Array(1))[0] });
      return answer();
    }

    const host = this.host();
    const phones = this.ctx.getWebSockets('phone').filter((p) => p.readyState === WebSocket.OPEN);
    if (!host || phones.length >= MAX_PHONES) {
      server.accept();
      if (host) shut(server, 4429, 'too many connections');
      else shut(server, 4503, 'the PC is not here');
      return answer();
    }
    const phone = ((host.deserializeAttachment() as { last: number }).last + 1) % 2 ** 32;
    host.serializeAttachment({ last: phone });
    this.ctx.acceptWebSocket(server, ['phone', String(phone)]);
    server.serializeAttachment({ phone });
    host.send(frame(OPEN, phone));
    return answer();
  }

  private host(): WebSocket | undefined {
    return this.ctx.getWebSockets(HOST).find((ws) => ws.readyState === WebSocket.OPEN);
  }

  private numberOf(ws: WebSocket): number | undefined {
    return (ws.deserializeAttachment() as { phone?: number }).phone;
  }

  async webSocketMessage(ws: WebSocket, message: ArrayBuffer | string): Promise<void> {
    const phone = this.numberOf(ws);
    if (typeof message === 'string') return;
    // A phone's message gets a head on its way to the PC; the PC's messages have theirs.
    const longest = phone === undefined ? MAX_MESSAGE + HEAD : MAX_MESSAGE;
    if (message.byteLength > longest) return shut(ws, 1009, 'message too long');
    if (phone !== undefined) {
      this.host()?.send(frame(DATA, phone, message));
      return;
    }
    if (message.byteLength < HEAD) return;
    const view = new DataView(message);
    const [to] = this.ctx.getWebSockets(String(view.getUint32(1)));
    if (!to || to.readyState !== WebSocket.OPEN) return;
    if (view.getUint8(0) === DATA) to.send(message.slice(HEAD));
    else if (view.getUint8(0) === CLOSE) shut(to, 1000, '');
  }

  async webSocketClose(ws: WebSocket): Promise<void> {
    this.left(ws);
    shut(ws, 1000, '');
  }

  async webSocketError(ws: WebSocket): Promise<void> {
    this.left(ws);
  }

  private left(ws: WebSocket): void {
    const phone = this.numberOf(ws);
    if (phone !== undefined) this.host()?.send(frame(CLOSE, phone));
    // Replaced by a new connection of the same PC: the phones were closed then.
    else if (!this.host()) for (const p of this.ctx.getWebSockets('phone')) shut(p, 4503, 'the PC left');
  }
}
