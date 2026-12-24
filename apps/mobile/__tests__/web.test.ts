import { codeFromHash, guessDeviceName } from '../src/features/pairing/webPairing';
import { webRecordingType } from '../src/features/voice/webMime';
import { openSocket } from '../src/services/socket.web';

describe('pairing link opened in a browser', () => {
  it('reads the code after #', () => {
    expect(codeFromHash('#c=ABCD2345')).toBe('ABCD2345');
    expect(codeFromHash('#c=abcd-2345')).toBe('ABCD2345');
  });
  it('ignores anything that is not a full code', () => {
    for (const h of ['', '#', '#c=', '#c=ABC', '#x=ABCD2345']) expect(codeFromHash(h)).toBe('');
  });
  it('suggests a readable name', () => {
    expect(guessDeviceName('Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X)')).toBe('iPhone');
    expect(guessDeviceName('Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)')).toBe('Mac browser');
    expect(guessDeviceName('Mozilla/5.0 (X11; Linux x86_64)')).toBe('Linux browser');
    expect(guessDeviceName('something else')).toBe('Browser');
  });
});

it('records in a type the browser supports', () => {
  expect(webRecordingType({ isTypeSupported: () => true })).toBe('audio/mp4');
  expect(webRecordingType({ isTypeSupported: (t) => t === 'audio/webm' })).toBe('audio/webm');
  expect(webRecordingType(undefined)).toBe('audio/webm');
});

it('keeps the credential out of the socket address', () => {
  const calls: unknown[][] = [];
  const g = globalThis as { WebSocket?: unknown };
  const before = g.WebSocket;
  g.WebSocket = class {
    constructor(...args: unknown[]) {
      calls.push(args);
    }
  };
  try {
    openSocket('wss://pc.example.ts.net/v1/ws', { Authorization: 'Bearer id.secret' });
  } finally {
    g.WebSocket = before;
  }
  expect(calls).toEqual([
    ['wss://pc.example.ts.net/v1/ws', ['jarvis.v1', 'jarvis.auth.id.secret']],
  ]);
});
