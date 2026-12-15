import {
  ENVELOPE_TTL_MS,
  PROTOCOL_VERSION,
  type CommandEnvelope,
  type CommandPayloads,
  type CommandType,
  type HelloFrame,
} from './types';

export interface EnvelopeDeps {
  /** Returns a fresh v4 UUID. */
  uuid: () => string;
  /** Current time in ms since epoch. */
  now: () => number;
}

/**
 * Builds a command envelope with a fresh request_id, issued_at = now and
 * expires_at = now + 30 s. Each call returns a new request_id: an envelope is
 * single-use and must never be re-sent after a reconnect.
 */
export function buildEnvelope<T extends CommandType>(
  type: T,
  payload: CommandPayloads[T],
  deps: EnvelopeDeps,
  taskId: string | null = null,
): CommandEnvelope<T> {
  const now = deps.now();
  return {
    protocol: PROTOCOL_VERSION,
    request_id: deps.uuid(),
    issued_at: toIso(now),
    expires_at: toIso(now + ENVELOPE_TTL_MS),
    type,
    task_id: taskId,
    payload,
  };
}

export function buildHello(lastSeq: number | null, bootId: string | null): HelloFrame {
  return { type: 'hello', last_seq: lastSeq, boot_id: bootId };
}

/** ISO-8601 in UTC with an explicit `Z` (the agent requires a timezone). */
export function toIso(ms: number): string {
  return new Date(ms).toISOString();
}

/**
 * How far the PC's clock is ahead of the phone's, from a server timestamp.
 * The agent rejects commands issued more than 30 s in the future or already
 * expired, so a phone or PC with a wrong clock would fail every command.
 * Differences under 5 s are network delay and ignored.
 */
export function skewOffset(serverMs: number, localMs: number): number {
  if (!Number.isFinite(serverMs)) return 0;
  const d = serverMs - localMs;
  return Math.abs(d) < 5_000 ? 0 : d;
}
