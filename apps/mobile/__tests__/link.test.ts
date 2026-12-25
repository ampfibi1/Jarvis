import { linkFetch, linkSocket } from '../src/services/link/api';
import { CHUNK, Channel, pack, unpack } from '../src/services/link/channel';
import { DIRECT_FIRST_MS, addresses, type RawSocket } from '../src/services/link/dial';
import { Cipher, Initiator } from '../src/services/link/noise';
import { directAddresses, linkTarget, newDirect, type LinkTarget } from '../src/services/link/target';

const hex = (s: string) => Uint8Array.from(s.match(/../g) ?? [], (b) => parseInt(b, 16));
const text = (b: Uint8Array) => new TextDecoder().decode(b);

// The same vector as in apps/desktop/tests/test_link.py, from the cacophony project.
const PC_KEY = '31e0303fd6418d2f8c0e78b91f22e8caed0fbe48656dcf4767e4834f701b8f62';
const EPHEMERAL = '893e28b9dc6ca8d611ab664754b8ceb7bac5117349a4439a6b0569da977c464a';
const REPLY =
  '95ebc60d2b1fa672c1f46a8aa265ef51bfe38e7ccb39ec5be34069f1448088438ea16e3701bc0d77744f117bee22451c9afa7f4cdbbcff00c04a8ee0913c88';

const start = () =>
  new Initiator(hex(PC_KEY), hex(EPHEMERAL), hex('4c756477696720766f6e204d69736573'), hex('4a6f686e2047616c74'));

describe('encryption', () => {
  it('matches the official Noise vector', () => {
    const phone = start();
    expect(phone.hello).toEqual(
      hex(
        'ca35def5ae56cec33dc2036731ab14896bc4c75dbb07a61f879f8e3afa4c79448134d00711fdb390a0d178fa008f6d47d2891e5ea18ae136c3b4c23ac384efb0',
      ),
    );
    const { payload, reading, writing } = phone.finish(hex(REPLY));
    expect(text(payload)).toBe('Murray Rothbard');
    expect(writing.encrypt(hex('462e20412e20486179656b'))).toEqual(
      hex('a62de29ce27cb80245d440d986ed816c156e9d757d7008df2198b0'),
    );
    expect(text(reading.decrypt(hex('174a35f11c689f4530d7208618e0564ae12f2f50ba8eb4df5382ff')))).toBe('Carl Menger');
  });

  it('refuses a PC with another key, and anything changed or repeated', () => {
    const changed = hex(REPLY);
    changed[40] = (changed[40] ?? 0) ^ 1;
    expect(() => start().finish(changed)).toThrow();
    expect(() => start().finish(new Uint8Array(48))).toThrow();
    const [a, b] = [new Cipher(new Uint8Array(32)), new Cipher(new Uint8Array(32))];
    const sealed = a.encrypt(hex('01'));
    expect(b.decrypt(sealed)).toEqual(hex('01'));
    expect(() => b.decrypt(sealed)).toThrow();
  });

  it.each([0, 1, CHUNK - 1, CHUNK, CHUNK + 1, 2 * CHUNK + 5])('splits and joins %i bytes', (n) => {
    const key = () => new Cipher(new Uint8Array(32).fill(3));
    const data = new Uint8Array(n).map((_, i) => i % 251);
    const sent = new Channel({ payload: data, reading: key(), writing: key() }).seal(data);
    const there = new Channel({ payload: data, reading: key(), writing: key() });
    const got = sent.map((s) => there.open(s));
    expect(got.slice(0, -1).every((g) => g === null)).toBe(true);
    expect(got.at(-1)).toEqual(data);
  });

  it('packs a head and a body', () => {
    const { head, body } = unpack(pack({ status: 200 }, hex('0a0b')));
    expect(head).toEqual({ status: 200 });
    expect(Array.from(body)).toEqual([10, 11]);
  });
});

const KEY = 'MeAwP9ZBjS-MDni5HyLoyu0Pvkhlbc9HZ-SDT3Abj2I';
const TARGET: LinkTarget = {
  key: KEY,
  relay: 'https://relay.example.com',
  room: 'a'.repeat(22),
  direct: ['192.168.1.5:8766'],
};

describe('where the PC is', () => {
  it('only sends the phone to home networks', () => {
    expect(directAddresses(['192.168.1.5:8766', '10.0.0.2:8766', '172.20.1.2:8766'])).toHaveLength(3);
    for (const bad of ['8.8.8.8:80', '172.32.0.1:80', '127.0.0.1:80', 'evil.example:80', '192.168.1.5:80/x', '192.168.1.5']) {
      expect(directAddresses([bad])).toEqual([]);
    }
    expect(directAddresses('192.168.1.5:8766')).toEqual([]);
  });

  it('needs a key and at least one way', () => {
    expect(linkTarget({ key: KEY, direct: '192.168.1.5:8766' })).toEqual({ key: KEY, direct: ['192.168.1.5:8766'] });
    expect(linkTarget({ key: 'short', direct: '192.168.1.5:8766' })).toBeNull();
    expect(linkTarget({ key: KEY, relay: 'https://r.example', room: 'x' })).toBeNull();
  });

  it('uses the relay alone in a browser', () => {
    expect(addresses(TARGET, 'android').map((a) => a.url)).toEqual([
      'ws://192.168.1.5:8766/link',
      `wss://relay.example.com/v1/phone/${'a'.repeat(22)}`,
    ]);
    expect(addresses(TARGET, 'web').map((a) => a.route)).toEqual(['relay']);
  });
});

/** A network with a PC in it that uses the vector's keys. */
class FakeSocket implements RawSocket {
  static all: FakeSocket[] = [];
  binaryType = '';
  closed = false;
  sent: Uint8Array[] = [];
  onopen: (() => void) | null = null;
  onmessage: ((ev: { data?: unknown }) => void) | null = null;
  onerror: ((ev: unknown) => void) | null = null;
  onclose: ((ev: unknown) => void) | null = null;
  constructor(readonly url: string) {
    FakeSocket.all.push(this);
  }
  send(data: Uint8Array) {
    this.sent.push(data);
  }
  close() {
    this.closed = true;
  }
}

const deps = { open: (url: string) => new FakeSocket(url), random: () => hex(EPHEMERAL) };
const [direct, relay] = [() => FakeSocket.all[0]!, () => FakeSocket.all[1]!];

it('never forgets the only way to the PC', () => {
  const link: LinkTarget = { key: 'k', direct: ['192.168.1.5:8766'] };
  expect(newDirect(link, [])).toBeNull();
  expect(newDirect(link, ['192.168.1.5:8766'])).toBeNull();
  expect(newDirect(link, ['192.168.1.9:8766'])).toEqual(['192.168.1.9:8766']);
  expect(newDirect({ ...link, relay: 'https://relay.example' }, [])).toEqual([]);
});

describe('connecting', () => {
  beforeEach(() => {
    FakeSocket.all = [];
    jest.useFakeTimers();
  });
  afterEach(() => jest.useRealTimers());

  it('asks the relay a moment later, or at once when the home network fails', async () => {
    void linkFetch(TARGET, deps)('https://jarvis-pc/v1/healthz').catch(() => undefined);
    expect(FakeSocket.all).toHaveLength(1);
    await jest.advanceTimersByTimeAsync(DIRECT_FIRST_MS + 1);
    expect(relay().url).toContain('relay.example.com');

    FakeSocket.all = [];
    void linkFetch(TARGET, deps)('https://jarvis-pc/v1/healthz').catch(() => undefined);
    direct().onclose?.({});
    await jest.advanceTimersByTimeAsync(0);
    expect(FakeSocket.all).toHaveLength(2);
  });

  it('gives up when nobody answers, and never sends a request to a wrong PC', async () => {
    const answer = expect(linkFetch(TARGET, deps)('https://jarvis-pc/v1/stop', { method: 'POST' })).rejects.toThrow();
    for (const s of [direct, relay]) {
      s().onopen?.();
      s().onmessage?.({ data: new Uint8Array(48).fill(7).buffer });
      await jest.advanceTimersByTimeAsync(0);
    }
    await answer;
    for (const s of FakeSocket.all) {
      expect(s.sent).toHaveLength(1); // only the greeting
      expect(s.closed).toBe(true);
    }
  });

  it('stops when the request is given up', async () => {
    const ctrl = new AbortController();
    const answer = expect(
      linkFetch(TARGET, deps)('https://jarvis-pc/v1/status', { signal: ctrl.signal }),
    ).rejects.toThrow('aborted');
    ctrl.abort();
    await answer;
    expect(direct().closed).toBe(true);
    await jest.advanceTimersByTimeAsync(1000);
    expect(FakeSocket.all).toHaveLength(1);
  });

  it('reports a socket that cannot be opened as closed, once', async () => {
    const s = linkSocket(TARGET, undefined, deps)('https://jarvis-pc/v1/ws', {});
    const closed = jest.fn();
    s.onclose = closed;
    expect(() => s.send('x')).toThrow();
    direct().onclose?.({});
    await jest.advanceTimersByTimeAsync(0);
    relay().onclose?.({});
    await jest.advanceTimersByTimeAsync(0);
    expect(closed).toHaveBeenCalledTimes(1);
  });
  it('stays closed when the answer of the PC comes after closing', async () => {
    const session = start().finish(hex(REPLY));
    jest.spyOn(Initiator.prototype, 'finish').mockReturnValueOnce(session);
    const { key } = session.reading as unknown as { key: Uint8Array };
    const answers = new Channel({ ...session, writing: new Cipher(key) }); // the PC's side
    const connected = jest.fn();
    const s = linkSocket(TARGET, connected, deps)('https://jarvis-pc/v1/ws', {});
    const opened = jest.fn();
    s.onopen = opened;
    direct().onopen?.();
    direct().onmessage?.({ data: hex(REPLY).buffer });
    await jest.advanceTimersByTimeAsync(0);
    expect(direct().sent).toHaveLength(2); // the greeting and the request
    s.close();
    // React Native may still deliver what was on the way.
    direct().onmessage?.({ data: answers.seal(pack({ status: 101 }))[0]!.slice().buffer });
    expect(s.readyState).toBe(3);
    expect(opened).not.toHaveBeenCalled();
    expect(connected).not.toHaveBeenCalled();
  });
});
