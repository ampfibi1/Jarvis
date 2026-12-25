import { InputQueue, MIN_GAP_MS, RETRY_MS, type QueueTimers } from '../src/features/screen/inputQueue';
import type { ManualInputPayload } from '../src/protocol/types';
import { unrotate } from '../src/features/screen/FullScreen';

class FakeTimers implements QueueTimers {
  t = 1000;
  private due: Array<{ at: number; fn: () => void }> = [];
  now = () => this.t;
  setTimeout = (fn: () => void, ms: number) => {
    this.due.push({ at: this.t + ms, fn });
    return 0;
  };
  async advance(ms: number) {
    const end = this.t + ms;
    for (;;) {
      this.due.sort((a, b) => a.at - b.at);
      const next = this.due[0];
      if (!next || next.at > end) break;
      this.due.shift();
      this.t = next.at;
      next.fn();
      await flush();
    }
    this.t = end;
  }
}
const flush = () => new Promise<void>((r) => setImmediate(() => r()));

function setup(fail?: (p: ManualInputPayload, n: number) => string | null) {
  const timers = new FakeTimers();
  const sent: ManualInputPayload[] = [];
  const errors: unknown[] = [];
  let resolveCurrent: (() => void) | null = null;
  let calls = 0;
  const send = (p: ManualInputPayload) => {
    calls += 1;
    const code = fail?.(p, calls) ?? null;
    if (code) return Promise.reject(Object.assign(new Error(code), { code }));
    return new Promise<void>((res) => {
      resolveCurrent = () => {
        sent.push(p);
        res();
      };
    });
  };
  const q = new InputQueue(send, (e) => errors.push(e), () => {}, timers);
  const finish = async () => {
    const r = resolveCurrent;
    resolveCurrent = null;
    r?.();
    await flush();
  };
  return { q, timers, sent, errors, finish };
}

const move = (x: number, y: number): ManualInputPayload => ({ tool: 'mouse_move', args: { x, y } });
const scroll = (n: number): ManualInputPayload => ({
  tool: 'mouse_scroll',
  args: { x: 5, y: 5, notches: n },
});

test('moves queued while one is in flight collapse into the newest', async () => {
  const { q, timers, sent, finish } = setup();
  q.push(move(1, 1));
  q.push(move(2, 2));
  q.push(move(3, 3));
  await finish();
  await timers.advance(MIN_GAP_MS);
  await finish();
  expect(sent).toEqual([move(1, 1), move(3, 3)]);
});

test('scrolls add up but never re-send notches already in flight', async () => {
  const { q, timers, sent, finish } = setup();
  q.push(scroll(2));
  q.push(scroll(3));
  q.push(scroll(4));
  await finish();
  await timers.advance(MIN_GAP_MS);
  await finish();
  expect(sent).toEqual([scroll(2), scroll(7)]);
});

test('clicks keep their order after moves', async () => {
  const { q, timers, sent, finish } = setup();
  const click: ManualInputPayload = {
    tool: 'mouse_click',
    args: { x: 3, y: 3, button: 'left', count: 1 },
  };
  q.push(move(1, 1));
  q.push(move(3, 3));
  q.push(click);
  for (let i = 0; i < 3; i++) {
    await finish();
    await timers.advance(MIN_GAP_MS);
  }
  expect(sent).toEqual([move(1, 1), move(3, 3), click]);
});

test('a click is retried when the PC is busy, other errors are reported', async () => {
  const { q, timers, sent, errors, finish } = setup((p, n) => (n === 1 ? 'BUSY' : null));
  const click: ManualInputPayload = {
    tool: 'mouse_click',
    args: { x: 3, y: 3, button: 'right', count: 1 },
  };
  q.push(click);
  await flush();
  await timers.advance(RETRY_MS);
  await finish();
  expect(sent).toEqual([click]);
  expect(errors).toEqual([]);

  const r = setup(() => 'NOT_IN_CONTROL');
  r.q.push(click);
  await flush();
  expect(r.errors).toHaveLength(1);
});

test('a busy move is dropped silently when a newer one waits', async () => {
  const { q, timers, sent, errors, finish } = setup((p, n) => (n === 1 ? 'BUSY' : null));
  q.push(move(1, 1));
  q.push(move(9, 9));
  await flush();
  await timers.advance(MIN_GAP_MS);
  await finish();
  expect(sent).toEqual([move(9, 9)]);
  expect(errors).toEqual([]);
});

test('drags on a rotated full-screen view map onto the picture', () => {
  expect(unrotate(0, 10, true)).toEqual({ dx: 10, dy: -0 });
  expect(unrotate(10, 0, true)).toEqual({ dx: 0, dy: -10 });
  expect(unrotate(3, 4, false)).toEqual({ dx: 3, dy: 4 });
});

test('a send that throws synchronously is reported and does not jam the queue', async () => {
  const timers = new FakeTimers();
  const errors: unknown[] = [];
  const sent: ManualInputPayload[] = [];
  let first = true;
  const q = new InputQueue(
    (p) => {
      if (first) {
        first = false;
        throw new Error('not paired');
      }
      sent.push(p);
      return Promise.resolve();
    },
    (e) => errors.push(e),
    () => {},
    timers,
  );
  q.push(scroll(1));
  await flush();
  q.push(scroll(-1));
  await timers.advance(MIN_GAP_MS);
  await flush();
  expect(errors).toHaveLength(1);
  expect(sent).toEqual([scroll(-1)]);
});

it('control given back: a click the PC had refused is not tried again, and is no error', async () => {
  let calls = 0;
  let refuse: (e: unknown) => void = () => undefined;
  const timers = new FakeTimers();
  const errors: unknown[] = [];
  const q = new InputQueue(
    () => {
      calls += 1;
      return new Promise((_ok, no) => (refuse = no));
    },
    (e) => errors.push(e),
    () => {},
    timers,
  );
  q.push({ tool: 'mouse_click', args: { x: 1, y: 1, button: 'left', count: 1 } });
  q.clear();
  refuse(Object.assign(new Error('BUSY'), { code: 'BUSY' }));
  await flush();
  await timers.advance(RETRY_MS * 10);
  expect(calls).toBe(1);
  // Also one that failed for good: nobody waits for it any more.
  q.push({ tool: 'mouse_click', args: { x: 1, y: 1, button: 'left', count: 1 } });
  await timers.advance(MIN_GAP_MS);
  expect(calls).toBe(2);
  q.clear();
  refuse(Object.assign(new Error('NOT_IN_CONTROL'), { code: 'NOT_IN_CONTROL' }));
  await flush();
  expect(errors).toEqual([]);
});
