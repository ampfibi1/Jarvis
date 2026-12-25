import { pairTarget, parsePairLink } from '../src/features/pairing/pairLink';

const K = 'MeAwP9ZBjS-MDni5HyLoyu0Pvkhlbc9HZ-SDT3Abj2I';
const I = 'b'.repeat(22);

describe('the QR code of the PC window', () => {
  it('reads both forms', () => {
    expect(parsePairLink(`https://Relay.example.com/pair#k=${K}&c=ABCD2345&i=${I}&d=192.168.1.5:8766`)).toEqual({
      baseUrl: 'https://jarvis-pc',
      code: 'ABCD2345',
      link: { key: K, relay: 'https://relay.example.com', room: I, direct: ['192.168.1.5:8766'] },
    });
    expect(parsePairLink(`jarvis://pair?k=${K}&c=abcd2345&d=192.168.1.5:8766`)).toEqual({
      baseUrl: 'https://jarvis-pc',
      code: 'ABCD2345',
      link: { key: K, direct: ['192.168.1.5:8766'] },
    });
  });

  it('a link for the app may name the relay, but only a safe one', () => {
    const link = (r: string) => pairTarget({ k: K, c: 'ABCD2345', i: I, r })?.link;
    expect(link('https://relay.example.com')).toMatchObject({ relay: 'https://relay.example.com', room: I });
    for (const bad of ['http://relay.example.com', 'https://a@relay.example.com', 'https://relay.example.com/x']) {
      expect(link(bad)).toBeUndefined();
    }
  });

  it('knows the codes of older versions', () => {
    expect(parsePairLink('jarvis://pair?u=https%3A%2F%2Fpc.tail1.ts.net&c=ABCD2345')).toBe('old');
    expect(parsePairLink('https://pc.tail1.ts.net/pair#c=ABCD2345')).toBe('old');
  });

  it('refuses everything else', () => {
    for (const bad of [
      'not a link',
      'https://example.com/',
      `http://relay.example.com/pair#k=${K}&c=ABCD2345&i=${I}`,
      `https://me:pw@relay.example.com/pair#k=${K}&c=ABCD2345&i=${I}`,
      `https://relay.example.com/other#k=${K}&c=ABCD2345&i=${I}`,
      `https://relay.example.com/pair#k=${K}&c=SHORT&i=${I}`,
      `https://relay.example.com/pair#k=${K}&c=ABCD2345`,
      `jarvis://pair?k=${K}&c=ABCD2345&d=8.8.8.8:80`,
      `jarvis://evil?k=${K}&c=ABCD2345&d=192.168.1.5:8766`,
    ]) {
      expect(parsePairLink(bad)).toBeNull();
    }
    expect(pairTarget({})).toBeNull();
  });
});
