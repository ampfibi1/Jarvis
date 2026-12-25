import { act, createElement } from 'react';
import { createRoot } from 'test-renderer';

import { KICK_GAP_MS, useLiveScreen } from '../src/features/screen/useLiveScreen';
import { store } from '../src/state/store';

let answer: () => void = () => undefined;
const mockCapture = jest.fn(() => new Promise<void>((r) => (answer = r)));
jest.mock('expo-router', () => {
  const { useEffect } = jest.requireActual<typeof import('react')>('react');
  return { useFocusEffect: (f: () => undefined | (() => void)) => useEffect(f, [f]) };
});
jest.mock('../src/services/session', () => ({
  captureScreen: () => mockCapture(),
  describeError: (e: Error) => e.message,
}));

let screen: ReturnType<typeof useLiveScreen>;
function Probe() {
  screen = useLiveScreen();
  return null;
}

let root: ReturnType<typeof createRoot>;
beforeEach(async () => {
  jest.useFakeTimers();
  mockCapture.mockClear();
  store.dispatch({ kind: 'connection', state: 'online' });
  root = createRoot();
  await act(async () => root.render(createElement(Probe)));
});
afterEach(async () => {
  await act(async () => root.unmount());
  jest.useRealTimers();
});

it('after a click it waits for a slow picture instead of asking all the time', async () => {
  expect(mockCapture).toHaveBeenCalledTimes(1); // this one takes long
  const timers = jest.spyOn(globalThis, 'setTimeout');
  await act(async () => {
    screen.kick();
    await jest.advanceTimersByTimeAsync(5_000);
  });
  expect(timers.mock.calls.length).toBeLessThan(10);
  timers.mockRestore();
  expect(mockCapture).toHaveBeenCalledTimes(1);
  // That picture was from before the click, so the next one follows at once.
  await act(async () => {
    answer();
    await jest.advanceTimersByTimeAsync(KICK_GAP_MS);
  });
  expect(mockCapture).toHaveBeenCalledTimes(2);
});

it('asks for nothing more once the page is gone', async () => {
  await act(async () => {
    screen.kick();
    await jest.advanceTimersByTimeAsync(200);
  });
  await act(async () => root.unmount());
  answer();
  await jest.advanceTimersByTimeAsync(2_000);
  expect(mockCapture).toHaveBeenCalledTimes(1);
});
