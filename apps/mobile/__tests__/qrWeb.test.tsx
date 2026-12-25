import { act, createElement } from 'react';
import { createRoot } from 'test-renderer';

import { QrScanner } from '../src/features/pairing/QrScanner.web';

// There is no real <video> here: a pretend one that always has a picture.
jest.mock('react', () => {
  const real = jest.requireActual<typeof import('react')>('react');
  const Video = ({ at }: { at: { current: unknown } }) => {
    at.current ??= { readyState: 4, play: () => Promise.resolve() };
    return null;
  };
  const make = real.createElement as (...a: unknown[]) => unknown;
  return {
    ...real,
    createElement: (type: unknown, props: { ref: unknown }, ...rest: unknown[]) =>
      type === 'video' ? make(Video, { at: props.ref }) : make(type, props, ...rest),
  };
});
const mockTarget = { code: 'ABCD2345' };
const mockOurs = jest.fn();
jest.mock('../src/features/pairing/pairLink', () => ({ parsePairLink: (s: string) => (s === 'jarvis' ? mockTarget : null) }));
jest.mock('../src/features/pairing/qrReader', () => ({ ourReader: () => Promise.resolve({ detect: mockOurs }) }));

const stop = jest.fn();
const run = async (theirs: (() => Promise<unknown>) | null) => {
  stop.mockClear();
  class Own {
    static getSupportedFormats = () => Promise.resolve(['qr_code']);
    detect = theirs;
  }
  Object.assign(globalThis, { window: Object.assign(globalThis.window ?? {}, { BarcodeDetector: theirs ? Own : undefined }) });
  Object.defineProperty(globalThis, 'navigator', {
    configurable: true,
    value: { mediaDevices: { getUserMedia: () => Promise.resolve({ getTracks: () => [{ stop }] }) } },
  });
  const onFound = jest.fn();
  const root = createRoot();
  await act(async () => root.render(createElement(QrScanner, { onFound, onCancel: () => undefined })));
  for (let i = 0; i < 20 && !onFound.mock.calls.length; i++) await act(() => new Promise((r) => setTimeout(r, 50)));
  await act(async () => root.unmount());
  return onFound;
};

it("reads with the browser's own reader", async () => {
  const found = await run(() => Promise.resolve([{ rawValue: 'something else' }, { rawValue: 'jarvis' }]));
  expect(found).toHaveBeenCalledWith(mockTarget);
  expect(mockOurs).not.toHaveBeenCalled();
  expect(stop).toHaveBeenCalled(); // the camera is off again
});

it('uses its own reader when the one of the browser fails, and survives a bad picture', async () => {
  mockOurs.mockRejectedValueOnce(new Error('bad picture')).mockResolvedValue([{ rawValue: 'jarvis' }]);
  const found = await run(() => Promise.reject(new Error('no service')));
  expect(found).toHaveBeenCalledTimes(1);
  expect(mockOurs).toHaveBeenCalledTimes(2);
  expect(stop).toHaveBeenCalled();
});
