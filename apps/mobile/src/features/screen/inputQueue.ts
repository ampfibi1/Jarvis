import type { ManualInputPayload } from '../../protocol/types';

/** Errors worth retrying: the PC was busy with a screenshot or the action budget was spent. */
const RETRYABLE = new Set(['BUSY', 'RATE_LIMITED']);
export const RETRY_MS = 120;
/** Gap between inputs: keeps moves under the agent's 10 actions/s (screenshots share it). */
export const MIN_GAP_MS = 120;
const MAX_TRIES = 6;

export interface QueueTimers {
  now: () => number;
  setTimeout: (fn: () => void, ms: number) => unknown;
}

const defaultTimers: QueueTimers = {
  now: () => Date.now(),
  setTimeout: (fn, ms) => setTimeout(fn, ms),
};

function errorCode(e: unknown): string | null {
  if (e && typeof e === 'object' && 'code' in e) {
    const c = (e as { code: unknown }).code;
    return typeof c === 'string' ? c : null;
  }
  return null;
}

/**
 * Sends manual input to the PC one request at a time, like a touchpad driver:
 * - consecutive cursor moves collapse into the newest position,
 * - consecutive scrolls at the same point add up their notches,
 * - clicks and keys keep their order and are retried when the PC is busy.
 */
export class InputQueue {
  private queue: ManualInputPayload[] = [];
  private current: ManualInputPayload | null = null;
  private inFlight = false;
  private lastSent = -Infinity;
  private tries = 0;
  private timerArmed = false;
  /** clear() came while a request was under way: it is not tried again. */
  private dropped = false;

  constructor(
    private readonly send: (p: ManualInputPayload) => Promise<unknown>,
    private readonly onError: (e: unknown, p: ManualInputPayload) => void,
    private readonly onSent: (p: ManualInputPayload) => void = () => {},
    private readonly timers: QueueTimers = defaultTimers,
  ) {}

  get pending(): readonly ManualInputPayload[] {
    return this.queue;
  }

  push(p: ManualInputPayload): void {
    const last = this.queue[this.queue.length - 1];
    if (last && last.tool === 'mouse_move' && p.tool === 'mouse_move') {
      this.queue[this.queue.length - 1] = p;
    } else if (
      last &&
      last.tool === 'mouse_scroll' &&
      p.tool === 'mouse_scroll' &&
      last.args.x === p.args.x &&
      last.args.y === p.args.y
    ) {
      const notches = Math.max(-20, Math.min(20, last.args.notches + p.args.notches));
      this.queue[this.queue.length - 1] = { tool: 'mouse_scroll', args: { ...last.args, notches } };
    } else {
      this.queue.push(p);
    }
    this.pump();
  }

  /** Drops everything not yet sent. */
  clear(): void {
    this.queue = [];
    if (this.inFlight) this.dropped = true;
    else this.current = null;
  }

  private later(ms: number) {
    if (this.timerArmed) return;
    this.timerArmed = true;
    this.timers.setTimeout(() => {
      this.timerArmed = false;
      this.pump();
    }, ms);
  }

  private pump(): void {
    if (this.inFlight || this.timerArmed) return;
    const wait = this.lastSent + MIN_GAP_MS - this.timers.now();
    if (!this.current) {
      const next = this.queue.shift();
      if (!next) return;
      if (next.tool === 'mouse_scroll' && next.args.notches === 0) {
        this.pump();
        return;
      }
      this.current = next;
      this.tries = 0;
    }
    if (wait > 0) {
      this.later(wait);
      return;
    }
    const p = this.current;
    this.inFlight = true;
    this.lastSent = this.timers.now();
    // send() may throw synchronously (e.g. not paired): treat that as a failed send.
    new Promise<unknown>((resolve) => resolve(this.send(p))).then(
      () => {
        this.inFlight = false;
        this.dropped = false;
        this.current = null;
        this.onSent(p);
        this.pump();
      },
      (e: unknown) => {
        this.inFlight = false;
        if (this.dropped) {
          this.dropped = false;
          this.current = null;
          this.pump();
          return;
        }
        const code = errorCode(e);
        const retryable = code !== null && RETRYABLE.has(code);
        // A newer cursor position is waiting: skip retrying this one.
        const superseded = p.tool === 'mouse_move' && this.queue[0]?.tool === 'mouse_move';
        if (retryable && !superseded && this.tries < MAX_TRIES) {
          this.tries += 1;
          this.later(RETRY_MS);
          return;
        }
        this.current = null;
        // A dropped move is harmless (the next one carries the position).
        if (!(p.tool === 'mouse_move' && retryable)) this.onError(e, p);
        this.pump();
      },
    );
  }
}
