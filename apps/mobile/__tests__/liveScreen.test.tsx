import { act, createElement } from 'react';
import { createRoot } from 'test-renderer';

import { KICK_GAP_MS, useLiveScreen } from '../src/features/screen/useLiveScreen';
import type { AgentEvent } from '../src/protocol/types';
import { store } from '../src/state/store';

let answer: () => void = () => undefined;
const mockCapture = jest.fn((..._asked: unknown[]) => new Promise<void>((r) => (answer = r)));
jest.mock('expo-router', () => {
  const { useEffect } = jest.requireActual<typeof import('react')>('react');
  return { useFocusEffect: (f: () => undefined | (() => void)) => useEffect(f, [f]) };
});
jest.mock('../src/services/session', () => ({
  captureScreen: (...asked: unknown[]) => mockCapture(...asked),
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

describe('a PC that answers when something changes', () => {
  const live = (on: boolean) => act(async () => store.dispatch({ kind: 'event', event: status(on) }));
  const status = (on: boolean) => ({ type: 'status', payload: { live_screen: on } }) as unknown as AgentEvent;
  const picture = (payload: object) => ({ type: 'screenshot', payload }) as unknown as AgentEvent;
  afterEach(() => live(false));

  it('is asked for the next picture as soon as one is here, and told which one that is', async () => {
    mockCapture.mockClear();
    await live(true);
    expect(mockCapture).toHaveBeenCalledTimes(1);
    await act(async () => {
      store.dispatch({ kind: 'event', event: picture({ id: 7, mime: 'image/jpeg', image_base64: 'AA' }) });
      answer();
    });
    expect(mockCapture).toHaveBeenCalledTimes(2);
    expect(mockCapture).toHaveBeenLastCalledWith(expect.any(Number), 0, 7);
    // It is waiting already, so a click asks for nothing more.
    await act(async () => {
      screen.kick();
      await jest.advanceTimersByTimeAsync(5_000);
    });
    expect(mockCapture).toHaveBeenCalledTimes(2);
  });

  it('is not asked without a pause when it fails', async () => {
    mockCapture.mockClear();
    mockCapture.mockImplementation(() => Promise.reject(new Error('no picture')));
    await live(true);
    await act(async () => jest.advanceTimersByTimeAsync(3_000));
    expect(mockCapture.mock.calls.length).toBeLessThanOrEqual(5);
    expect(screen.error).toBe('no picture');
    mockCapture.mockImplementation(() => new Promise<void>((r) => (answer = r)));
  });
});
