import { pairTargetFromParams, parsePairLink } from '../src/features/pairing/pairLink';

const URL_ = 'https://my-pc.tail1234.ts.net';

describe('parsePairLink', () => {
  it('reads the link the PC window encodes in its QR code', () => {
    const link = `jarvis://pair?u=${encodeURIComponent(URL_)}&c=ABCD2345`;
    expect(parsePairLink(link)).toEqual({ baseUrl: URL_, code: 'ABCD2345' });
  });

  it('rejects anything that is not a Tailscale https address', () => {
    const bad = [
      'https://my-pc.tail1234.ts.net',
      `jarvis://evil?u=${encodeURIComponent(URL_)}&c=ABCD2345`,
      `jarvis://pair?u=${encodeURIComponent('https://evil.example.com')}&c=ABCD2345`,
      `jarvis://pair?u=${encodeURIComponent('http://my-pc.tail1234.ts.net')}&c=ABCD2345`,
      `jarvis://pair?u=${encodeURIComponent('https://me:pw@my-pc.tail1234.ts.net')}&c=ABCD2345`,
      `jarvis://pair?u=${encodeURIComponent('https://evil.example.com/.ts.net')}&c=ABCD2345`,
      `jarvis://pair?u=${encodeURIComponent(URL_)}&c=SHORT`,
      `jarvis://pair?u=${encodeURIComponent(URL_)}`,
      'not a url',
    ];
    for (const b of bad) expect(parsePairLink(b)).toBeNull();
  });

  it('accepts params from a deep link and normalises the code', () => {
    expect(pairTargetFromParams(URL_, 'abcd-2345')).toEqual({ baseUrl: URL_, code: 'ABCD2345' });
    expect(pairTargetFromParams(undefined, 'ABCD2345')).toBeNull();
  });
});
