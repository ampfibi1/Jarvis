import { buildEnvelope, buildHello, toIso } from '../src/protocol/envelope';
import { ENVELOPE_TTL_MS, PROTOCOL_VERSION } from '../src/protocol/types';

const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;

function deps(now = Date.UTC(2026, 11, 14, 19, 0, 0)) {
  let n = 0;
  return {
    uuid: () => {
      n += 1;
      return `00000000-0000-4000-8000-${String(n).padStart(12, '0')}`;
    },
    now: () => now,
  };
}

describe('buildEnvelope', () => {
  it('builds a protocol v1 command with a 30 s TTL and explicit UTC timezone', () => {
    const env = buildEnvelope(
      'task.submit',
      { instruction: 'open chrome', source: 'voice', language: 'banglish' },
      deps(),
    );
    expect(env).toEqual({
      protocol: PROTOCOL_VERSION,
      request_id: '00000000-0000-4000-8000-000000000001',
      issued_at: '2026-12-14T19:00:00.000Z',
      expires_at: '2026-12-14T19:00:30.000Z',
      type: 'task.submit',
      task_id: null,
      payload: { instruction: 'open chrome', source: 'voice', language: 'banglish' },
    });
    expect(Date.parse(env.expires_at) - Date.parse(env.issued_at)).toBe(ENVELOPE_TTL_MS);
    expect(ENVELOPE_TTL_MS).toBeLessThanOrEqual(60_000);
  });

  it('uses a fresh request_id for every envelope', () => {
    const d = deps();
    const a = buildEnvelope('emergency_stop', {}, d);
    const b = buildEnvelope('emergency_stop', {}, d);
    expect(a.request_id).not.toBe(b.request_id);
  });

  it('carries task_id when given', () => {
    const env = buildEnvelope(
      'task.cancel',
      { task_id: 'b7e1c5a2-1111-4222-8333-444455556666' },
      deps(),
      'b7e1c5a2-1111-4222-8333-444455556666',
    );
    expect(env.task_id).toBe('b7e1c5a2-1111-4222-8333-444455556666');
    expect(env.payload).toEqual({ task_id: 'b7e1c5a2-1111-4222-8333-444455556666' });
  });

  it('serialises approval.respond with step_hash', () => {
    const env = buildEnvelope(
      'approval.respond',
      { approval_id: 'a1', decision: 'approve', step_hash: 'h' },
      deps(),
    );
    expect(JSON.parse(JSON.stringify(env)).payload).toEqual({
      approval_id: 'a1',
      decision: 'approve',
      step_hash: 'h',
    });
  });

  it('default uuid source yields RFC 4122 v4 ids', () => {
    // eslint-disable-next-line @typescript-eslint/no-require-imports
    const { uuidv4 } = require('../src/util/uuid') as typeof import('../src/util/uuid');
    const env = buildEnvelope('status.get', {}, { uuid: uuidv4, now: Date.now });
    expect(env.request_id).toMatch(UUID_RE);
  });
});

describe('buildHello', () => {
  it('sends last_seq/boot_id (null on first connect)', () => {
    expect(buildHello(null, null)).toEqual({ type: 'hello', last_seq: null, boot_id: null });
    expect(buildHello(42, 'boot')).toEqual({ type: 'hello', last_seq: 42, boot_id: 'boot' });
  });
});

describe('toIso', () => {
  it('always ends in Z', () => {
    expect(toIso(0)).toBe('1970-01-01T00:00:00.000Z');
  });
});
