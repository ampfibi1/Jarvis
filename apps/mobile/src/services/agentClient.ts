import { buildEnvelope, buildHello, type EnvelopeDeps } from '../protocol/envelope';
import {
  isEventEnvelope,
  type AgentEvent,
  type CommandEnvelope,
  type CommandPayloads,
  type CommandType,
  type ErrorCode,
} from '../protocol/types';

/**
 * WebSocket client for `GET /v1/ws` (docs/API_PROTOCOL.md, "WebSocket").
 *
 * - Connects with `Authorization: Bearer <device_id>.<secret>` in the upgrade headers.
 * - First frame is `hello {last_seq, boot_id}`; the connection counts as online on `hello_ok`.
 * - Heartbeat watchdog: if nothing arrives for 45 s the socket is dropped and we reconnect.
 * - Reconnect backoff 1, 2, 5, 10, 30 s (stays at 30 s), reset after a `hello_ok`.
 * - Commands are correlated by `request_id`, each gets exactly one response event.
 * - Commands are NEVER queued while offline and NEVER re-sent after a reconnect:
 *   pending requests are rejected with `CONNECTION_LOST` when the socket drops.
 */

export type ConnectionState = 'idle' | 'connecting' | 'online' | 'reconnecting' | 'offline';

/** Minimal surface of the RN WebSocket that the client uses (lets tests inject a fake). */
export interface SocketLike {
  readyState: number;
  send(data: string): void;
  close(code?: number, reason?: string): void;
  onopen: (() => void) | null;
  onmessage: ((ev: { data?: unknown }) => void) | null;
  onerror: ((ev: unknown) => void) | null;
  onclose: ((ev: { code?: number; reason?: string }) => void) | null;
}

export type SocketFactory = (url: string, headers: Record<string, string>) => SocketLike;

export interface TimerApi {
  setTimeout: (fn: () => void, ms: number) => unknown;
  clearTimeout: (handle: unknown) => void;
}

export const BACKOFF_MS = [1_000, 2_000, 5_000, 10_000, 30_000] as const;
export const HEARTBEAT_TIMEOUT_MS = 45_000;
export const DEFAULT_REQUEST_TIMEOUT_MS = 20_000;

const WS_OPEN = 1;

export type ClientErrorCode = ErrorCode | 'NOT_CONNECTED' | 'CONNECTION_LOST' | 'TIMEOUT' | 'CLOSED';

export class AgentRequestError extends Error {
  readonly code: ClientErrorCode;
  readonly event: AgentEvent | null;
  constructor(code: ClientErrorCode, message: string, event: AgentEvent | null = null) {
    super(message);
    this.name = 'AgentRequestError';
    this.code = code;
    this.event = event;
  }
}

export interface AgentClientOptions {
  /** e.g. `wss://pc.tailnet.ts.net/v1/ws` */
  wsUrl: string;
  /** Full header value, e.g. `Bearer <device_id>.<secret>`. */
  authorization: string;
  socketFactory?: SocketFactory;
  timers?: TimerApi;
  envelopeDeps: EnvelopeDeps;
  requestTimeoutMs?: number;
  heartbeatTimeoutMs?: number;
  backoffMs?: readonly number[];
  /** Resume point from a previous session (optional). */
  lastSeq?: number | null;
  bootId?: string | null;
}

interface Pending {
  resolve: (ev: AgentEvent) => void;
  reject: (err: AgentRequestError) => void;
  timer: unknown;
}

type EventListener = (ev: AgentEvent) => void;
type StateListener = (s: ConnectionState) => void;

/** React Native's WebSocket takes a third `{headers}` argument (the DOM typing doesn't know it). */
type RNWebSocketCtor = new (
  url: string,
  protocols: string | string[] | null,
  options: { headers: Record<string, string> },
) => SocketLike;

const defaultSocketFactory: SocketFactory = (url, headers) =>
  new (WebSocket as unknown as RNWebSocketCtor)(url, null, { headers });

const defaultTimers: TimerApi = {
  setTimeout: (fn, ms) => setTimeout(fn, ms),
  clearTimeout: (h) => clearTimeout(h as ReturnType<typeof setTimeout>),
};

export class AgentClient {
  private readonly opts: Required<
    Omit<AgentClientOptions, 'lastSeq' | 'bootId' | 'socketFactory' | 'timers'>
  > & { socketFactory: SocketFactory; timers: TimerApi };

  private socket: SocketLike | null = null;
  private state: ConnectionState = 'idle';
  private helloDone = false;
  private stopped = true;
  private attempt = 0;
  private reconnectTimer: unknown = null;
  private watchdogTimer: unknown = null;
  private readonly pending = new Map<string, Pending>();
  private readonly eventListeners = new Set<EventListener>();
  private readonly stateListeners = new Set<StateListener>();

  /** Highest `seq` seen for `bootId`. */
  lastSeq: number | null;
  bootId: string | null;

  constructor(options: AgentClientOptions) {
    this.opts = {
      wsUrl: options.wsUrl,
      authorization: options.authorization,
      envelopeDeps: options.envelopeDeps,
      socketFactory: options.socketFactory ?? defaultSocketFactory,
      timers: options.timers ?? defaultTimers,
      requestTimeoutMs: options.requestTimeoutMs ?? DEFAULT_REQUEST_TIMEOUT_MS,
      heartbeatTimeoutMs: options.heartbeatTimeoutMs ?? HEARTBEAT_TIMEOUT_MS,
      backoffMs: options.backoffMs ?? BACKOFF_MS,
    };
    this.lastSeq = options.lastSeq ?? null;
    this.bootId = options.bootId ?? null;
  }

  // ------------------------------------------------------------------ public

  get connectionState(): ConnectionState {
    return this.state;
  }

  get isOnline(): boolean {
    return this.state === 'online';
  }

  start(): void {
    if (!this.stopped) return;
    this.stopped = false;
    this.attempt = 0;
    this.connect();
  }

  /** Closes the socket for good (unpair / app teardown). */
  stop(): void {
    this.stopped = true;
    this.clearReconnect();
    this.clearWatchdog();
    this.failAllPending('CLOSED', 'client stopped');
    const s = this.socket;
    this.socket = null;
    if (s) {
      detach(s);
      try {
        s.close(1000, 'client stop');
      } catch {
        /* ignore */
      }
    }
    this.setState('idle');
  }

  /** Drop the current socket and reconnect right away (e.g. app came to foreground). */
  reconnectNow(): void {
    if (this.stopped) return;
    this.clearReconnect();
    this.attempt = 0;
    this.dropSocket('manual reconnect', false);
    this.connect();
  }

  onEvent(fn: EventListener): () => void {
    this.eventListeners.add(fn);
    return () => this.eventListeners.delete(fn);
  }

  onStateChange(fn: StateListener): () => void {
    this.stateListeners.add(fn);
    return () => this.stateListeners.delete(fn);
  }

  /**
   * Sends one command and resolves with its response event. An `error` event
   * rejects with an AgentRequestError carrying the agent's code. Fails fast
   * with NOT_CONNECTED when offline (nothing is queued).
   *
   * `emergency_stop` is allowed as soon as the socket is open, even before hello_ok.
   */
  request<T extends CommandType>(
    type: T,
    payload: CommandPayloads[T],
    taskId: string | null = null,
  ): Promise<AgentEvent> {
    const s = this.socket;
    const canSend =
      s !== null &&
      s.readyState === WS_OPEN &&
      (this.helloDone || type === 'emergency_stop');
    if (!canSend) {
      return Promise.reject(new AgentRequestError('NOT_CONNECTED', 'not connected to the PC'));
    }
    const env: CommandEnvelope<T> = buildEnvelope(type, payload, this.opts.envelopeDeps, taskId);
    return new Promise<AgentEvent>((resolve, reject) => {
      const timer = this.opts.timers.setTimeout(() => {
        if (this.pending.delete(env.request_id)) {
          reject(new AgentRequestError('TIMEOUT', `no response to ${type}`));
        }
      }, this.opts.requestTimeoutMs);
      this.pending.set(env.request_id, { resolve, reject, timer });
      try {
        s.send(JSON.stringify(env));
      } catch {
        this.pending.delete(env.request_id);
        this.opts.timers.clearTimeout(timer);
        reject(new AgentRequestError('CONNECTION_LOST', 'send failed'));
      }
    });
  }

  /** Number of in-flight requests (for tests/diagnostics). */
  get pendingCount(): number {
    return this.pending.size;
  }

  // ----------------------------------------------------------------- private

  private connect(): void {
    if (this.stopped) return;
    // idle -> connecting (first attempt); online -> reconnecting; offline stays
    // offline until a hello_ok arrives so the badge doesn't flicker every 30 s.
    if (this.state === 'idle') this.setState('connecting');
    else if (this.state !== 'offline' && this.state !== 'connecting') this.setState('reconnecting');
    this.helloDone = false;
    let s: SocketLike;
    try {
      s = this.opts.socketFactory(this.opts.wsUrl, { Authorization: this.opts.authorization });
    } catch {
      this.scheduleReconnect();
      return;
    }
    this.socket = s;
    s.onopen = () => {
      if (this.socket !== s) return;
      this.armWatchdog();
      try {
        s.send(JSON.stringify(buildHello(this.lastSeq, this.bootId)));
      } catch {
        this.dropSocket('hello send failed', true);
      }
    };
    s.onmessage = (ev) => {
      if (this.socket !== s) return;
      this.armWatchdog();
      this.handleMessage(ev.data);
    };
    s.onerror = () => {
      /* onclose always follows; handled there */
    };
    s.onclose = () => {
      if (this.socket !== s) return;
      this.dropSocket('closed', true);
    };
    this.armWatchdog();
  }

  private handleMessage(raw: unknown): void {
    if (typeof raw !== 'string') return;
    let parsed: unknown;
    try {
      parsed = JSON.parse(raw);
    } catch {
      return;
    }
    if (!isEventEnvelope(parsed)) return;
    const ev = parsed;

    // Track resume point.
    if (ev.boot_id !== this.bootId) {
      this.bootId = ev.boot_id;
      this.lastSeq = ev.seq;
    } else if (this.lastSeq === null || ev.seq > this.lastSeq) {
      this.lastSeq = ev.seq;
    }

    if (ev.type === 'hello_ok') {
      this.helloDone = true;
      this.attempt = 0;
      this.setState('online');
    }

    if (ev.request_id) {
      const p = this.pending.get(ev.request_id);
      if (p) {
        this.pending.delete(ev.request_id);
        this.opts.timers.clearTimeout(p.timer);
        if (ev.type === 'error') {
          p.reject(new AgentRequestError(ev.payload.code, ev.payload.message, ev));
        } else {
          p.resolve(ev);
        }
      }
    }

    for (const fn of [...this.eventListeners]) {
      try {
        fn(ev);
      } catch {
        /* listener errors must not break the socket */
      }
    }
  }

  private dropSocket(reason: string, reconnect: boolean): void {
    const s = this.socket;
    this.socket = null;
    this.helloDone = false;
    this.clearWatchdog();
    if (s) {
      detach(s);
      try {
        s.close(4000, reason);
      } catch {
        /* ignore */
      }
    }
    // Never resend: whatever was in flight is reported as lost.
    this.failAllPending('CONNECTION_LOST', 'connection to the PC was lost');
    if (reconnect) this.scheduleReconnect();
  }

  private scheduleReconnect(): void {
    if (this.stopped) return;
    this.clearReconnect();
    const steps = this.opts.backoffMs;
    const delay = steps[Math.min(this.attempt, steps.length - 1)] ?? 30_000;
    this.attempt += 1;
    this.setState(this.attempt >= steps.length ? 'offline' : 'reconnecting');
    this.reconnectTimer = this.opts.timers.setTimeout(() => {
      this.reconnectTimer = null;
      this.connect();
    }, delay);
  }

  private armWatchdog(): void {
    this.clearWatchdog();
    this.watchdogTimer = this.opts.timers.setTimeout(() => {
      this.watchdogTimer = null;
      this.dropSocket('heartbeat timeout', true);
    }, this.opts.heartbeatTimeoutMs);
  }

  private clearWatchdog(): void {
    if (this.watchdogTimer !== null) {
      this.opts.timers.clearTimeout(this.watchdogTimer);
      this.watchdogTimer = null;
    }
  }

  private clearReconnect(): void {
    if (this.reconnectTimer !== null) {
      this.opts.timers.clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
  }

  private failAllPending(code: ClientErrorCode, message: string): void {
    const entries = [...this.pending.values()];
    this.pending.clear();
    for (const p of entries) {
      this.opts.timers.clearTimeout(p.timer);
      p.reject(new AgentRequestError(code, message));
    }
  }

  private setState(s: ConnectionState): void {
    if (this.state === s) return;
    this.state = s;
    for (const fn of [...this.stateListeners]) {
      try {
        fn(s);
      } catch {
        /* ignore */
      }
    }
  }
}

function detach(s: SocketLike): void {
  s.onopen = null;
  s.onmessage = null;
  s.onerror = null;
  s.onclose = null;
}

/** `https://host` -> `wss://host/v1/ws` (and http -> ws for dev only). */
export function toWsUrl(baseUrl: string): string {
  const trimmed = baseUrl.replace(/\/+$/, '');
  if (trimmed.startsWith('https://')) return `wss://${trimmed.slice('https://'.length)}/v1/ws`;
  if (trimmed.startsWith('http://')) return `ws://${trimmed.slice('http://'.length)}/v1/ws`;
  throw new Error('baseUrl must start with https://');
}
