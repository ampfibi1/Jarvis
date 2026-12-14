import {
  AgentClient,
  AgentRequestError,
  BACKOFF_MS,
  HEARTBEAT_TIMEOUT_MS,
  toWsUrl,
  type ConnectionState,
  type SocketLike,
} from '../src/services/agentClient';
import type { AgentEvent } from '../src/protocol/types';
import { BOOT, ev, resetSeq } from './helpers/fixtures';

class FakeSocket implements SocketLike {
  readyState = 0;
  sent: string[] = [];
  closed = false;
  onopen: (() => void) | null = null;
  onmessage: ((ev: { data?: unknown }) => void) | null = null;
  onerror: ((ev: unknown) => void) | null = null;
  onclose: ((ev: { code?: number; reason?: string }) => void) | null = null;
  constructor(
    readonly url: string,
    readonly headers: Record<string, string>,
  ) {}
  send(data: string) {
    if (this.readyState !== 1) throw new Error('not open');
    this.sent.push(data);
  }
  close() {
    this.closed = true;
    this.readyState = 3;
  }
  // --- test helpers
  open() {
    this.readyState = 1;
    this.onopen?.();
  }
  receive(e: AgentEvent | object) {
    this.onmessage?.({ data: JSON.stringify(e) });
  }
  serverClose() {
    this.readyState = 3;
    this.onclose?.({ code: 1006 });
  }
  frames(): Array<Record<string, unknown>> {
    return this.sent.map((s) => JSON.parse(s) as Record<string, unknown>);
  }
}

function setup(opts: { lastSeq?: number | null; bootId?: string | null } = {}) {
  const sockets: FakeSocket[] = [];
  let n = 0;
  const client = new AgentClient({
    wsUrl: 'wss://pc.tailnet.ts.net/v1/ws',
    authorization: 'Bearer dev1.secret',
    socketFactory: (url, headers) => {
      const s = new FakeSocket(url, headers);
      sockets.push(s);
      return s;
    },
    envelopeDeps: {
      uuid: () => {
        n += 1;
        return `aaaaaaaa-0000-4000-8000-${String(n).padStart(12, '0')}`;
      },
      now: () => Date.now(),
    },
    requestTimeoutMs: 5_000,
    ...opts,
  });
  const states: ConnectionState[] = [];
  client.onStateChange((s) => states.push(s));
  const events: AgentEvent[] = [];
  client.onEvent((e) => events.push(e));
  const last = () => sockets[sockets.length - 1]!;
  return { client, sockets, states, events, last };
}

function goOnline(sock: FakeSocket) {
  sock.open();
  sock.receive(ev('hello_ok', { state: 'ready', control_owner: 'ai' }));
}

beforeEach(() => {
  jest.useFakeTimers();
  resetSeq(0);
});
afterEach(() => {
  jest.useRealTimers();
});

describe('AgentClient handshake', () => {
  it('connects with the Authorization header and sends hello first', () => {
    const { client, last, states } = setup();
    client.start();
    expect(last().url).toBe('wss://pc.tailnet.ts.net/v1/ws');
    expect(last().headers).toEqual({ Authorization: 'Bearer dev1.secret' });
    last().open();
    expect(last().frames()[0]).toEqual({ type: 'hello', last_seq: null, boot_id: null });
    expect(client.isOnline).toBe(false);
    last().receive(ev('hello_ok', { state: 'ready', control_owner: 'ai' }));
    expect(client.isOnline).toBe(true);
    expect(states).toEqual(['connecting', 'online']);
    client.stop();
  });

  it('resumes with last_seq/boot_id after a reconnect', () => {
    const { client, sockets, last } = setup();
    client.start();
    goOnline(last());
    last().receive(ev('heartbeat', {}, { seq: 7 }));
    last().serverClose();
    jest.advanceTimersByTime(BACKOFF_MS[0]);
    expect(sockets).toHaveLength(2);
    last().open();
    expect(last().frames()[0]).toEqual({ type: 'hello', last_seq: 7, boot_id: BOOT });
    client.stop();
  });

  it('adopts a new boot_id (agent restarted) and its seq', () => {
    const { client, last } = setup({ lastSeq: 100, bootId: 'old-boot' });
    client.start();
    last().open();
    expect(last().frames()[0]).toEqual({ type: 'hello', last_seq: 100, boot_id: 'old-boot' });
    last().receive(ev('hello_ok', { control_owner: 'ai' }, { seq: 1 }));
    expect(client.bootId).toBe(BOOT);
    expect(client.lastSeq).toBe(1);
    client.stop();
  });
});

describe('AgentClient request/response correlation', () => {
  it('resolves with the event that carries the same request_id', async () => {
    const { client, last, events } = setup();
    client.start();
    goOnline(last());
    const p = client.request('task.submit', { instruction: 'open chrome', source: 'text', language: null });
    const frame = last().frames()[1]!;
    expect(frame).toMatchObject({ protocol: 1, type: 'task.submit', task_id: null });
    // An unrelated async event first, then the response.
    last().receive(ev('heartbeat', {}));
    last().receive(
      ev(
        'task_created',
        {
          task: {
            task_id: 't1',
            instruction: 'open chrome',
            source: 'text',
            state: 'created',
            created_at: '',
            updated_at: '',
            steps: [],
            message: null,
            question: null,
            origin_device: null,
          },
        },
        { request_id: frame.request_id as string },
      ),
    );
    const res = await p;
    expect(res.type).toBe('task_created');
    expect(client.pendingCount).toBe(0);
    // listeners still see every event, including responses
    expect(events.map((e) => e.type)).toEqual(['hello_ok', 'heartbeat', 'task_created']);
    client.stop();
  });

  it('rejects with the agent error code on an error event', async () => {
    const { client, last } = setup();
    client.start();
    goOnline(last());
    const p = client.request('manual.input', { tool: 'mouse_click', args: { x: 1, y: 2 } });
    const rid = last().frames()[1]!.request_id as string;
    last().receive(ev('error', { code: 'NOT_IN_CONTROL', message: 'take control' }, { request_id: rid }));
    await expect(p).rejects.toMatchObject({ code: 'NOT_IN_CONTROL' });
    client.stop();
  });

  it('times out a request that never gets an answer', async () => {
    const { client, last } = setup();
    client.start();
    goOnline(last());
    const p = client.request('screen.capture', { monitor: 0, max_width: 1280 });
    jest.advanceTimersByTime(5_001);
    await expect(p).rejects.toMatchObject({ code: 'TIMEOUT' });
    expect(client.pendingCount).toBe(0);
    client.stop();
  });

  it('fails fast while offline and never queues', async () => {
    const { client, last } = setup();
    client.start();
    await expect(client.request('control.take', {})).rejects.toBeInstanceOf(AgentRequestError);
    await expect(client.request('control.take', {})).rejects.toMatchObject({ code: 'NOT_CONNECTED' });
    goOnline(last());
    // nothing but hello was sent
    expect(last().frames()).toHaveLength(1);
    client.stop();
  });

  it('allows emergency_stop as soon as the socket is open (before hello_ok)', () => {
    const { client, last } = setup();
    client.start();
    last().open();
    void client.request('emergency_stop', {}).catch(() => undefined);
    expect(last().frames()[1]).toMatchObject({ type: 'emergency_stop' });
    client.stop();
  });
});

describe('AgentClient reconnect', () => {
  it('rejects in-flight commands on disconnect and never re-sends them', async () => {
    const { client, sockets, last } = setup();
    client.start();
    goOnline(last());
    const p = client.request('task.submit', { instruction: 'x', source: 'text', language: null });
    const sentId = last().frames()[1]!.request_id;
    last().serverClose();
    await expect(p).rejects.toMatchObject({ code: 'CONNECTION_LOST' });
    jest.advanceTimersByTime(BACKOFF_MS[0]);
    goOnline(sockets[1]!);
    // Only the hello frame on the new socket; the old command is not replayed.
    expect(sockets[1]!.frames()).toEqual([{ type: 'hello', last_seq: expect.any(Number), boot_id: BOOT }]);
    expect(sockets[1]!.sent.join()).not.toContain(String(sentId));
    client.stop();
  });

  it('backs off 1, 2, 5, 10, 30, 30 s and reports reconnecting then offline', () => {
    const { client, sockets, last, states } = setup();
    client.start();
    const expected = [1_000, 2_000, 5_000, 10_000, 30_000, 30_000];
    for (const [i, delay] of expected.entries()) {
      last().serverClose();
      const before = sockets.length;
      jest.advanceTimersByTime(delay - 1);
      expect(sockets.length).toBe(before);
      jest.advanceTimersByTime(1);
      expect(sockets.length).toBe(before + 1);
      expect(i).toBeGreaterThanOrEqual(0);
    }
    expect(states).toContain('reconnecting');
    expect(states[states.length - 1]).toBe('offline');
    client.stop();
  });

  it('resets the backoff after a successful hello_ok', () => {
    const { client, sockets, last } = setup();
    client.start();
    last().serverClose();
    jest.advanceTimersByTime(1_000);
    last().serverClose();
    jest.advanceTimersByTime(2_000);
    goOnline(last());
    last().serverClose();
    const before = sockets.length;
    jest.advanceTimersByTime(1_000);
    expect(sockets.length).toBe(before + 1);
    client.stop();
  });

  it('drops the socket and reconnects when nothing arrives for 45 s', () => {
    const { client, sockets, last } = setup();
    client.start();
    goOnline(last());
    jest.advanceTimersByTime(HEARTBEAT_TIMEOUT_MS - 1);
    last().receive(ev('heartbeat', {})); // resets the watchdog
    jest.advanceTimersByTime(HEARTBEAT_TIMEOUT_MS - 1);
    expect(sockets).toHaveLength(1);
    jest.advanceTimersByTime(1);
    expect(sockets[0]!.closed).toBe(true);
    expect(client.connectionState).toBe('reconnecting');
    jest.advanceTimersByTime(BACKOFF_MS[0]);
    expect(sockets).toHaveLength(2);
    client.stop();
  });

  it('stop() closes for good and does not reconnect', () => {
    const { client, sockets, last } = setup();
    client.start();
    goOnline(last());
    client.stop();
    expect(sockets[0]!.closed).toBe(true);
    jest.advanceTimersByTime(120_000);
    expect(sockets).toHaveLength(1);
    expect(client.connectionState).toBe('idle');
  });

  it('ignores late messages from a replaced socket', () => {
    const { client, sockets, last, events } = setup();
    client.start();
    goOnline(last());
    const old = sockets[0]!;
    const oldHandler = old.onmessage;
    client.reconnectNow();
    expect(sockets).toHaveLength(2);
    oldHandler?.({ data: JSON.stringify(ev('heartbeat', {})) });
    expect(events.map((e) => e.type)).toEqual(['hello_ok']);
    client.stop();
  });

  it('ignores malformed frames', () => {
    const { client, last, events } = setup();
    client.start();
    goOnline(last());
    last().onmessage?.({ data: 'not json' });
    last().receive({ hello: 'world' });
    expect(events).toHaveLength(1);
    client.stop();
  });
});

describe('toWsUrl', () => {
  it('maps https to wss and appends /v1/ws', () => {
    expect(toWsUrl('https://pc.tailnet.ts.net/')).toBe('wss://pc.tailnet.ts.net/v1/ws');
    expect(toWsUrl('http://10.0.2.2:8765')).toBe('ws://10.0.2.2:8765/v1/ws');
    expect(() => toWsUrl('ftp://x')).toThrow();
  });
});
