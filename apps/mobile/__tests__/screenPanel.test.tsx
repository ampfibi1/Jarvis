import { act, createElement } from 'react';
import { createRoot, type TestInstance } from 'test-renderer';

import { ScreenPanel } from '../src/features/screen/ScreenPanel';
import { store } from '../src/state/store';

const mockCapture = jest.fn((): Promise<void> => Promise.resolve());
jest.mock('expo-router', () => {
  const { useEffect } = jest.requireActual<typeof import('react')>('react');
  return { useFocusEffect: (f: () => undefined | (() => void)) => useEffect(f, [f]) };
});
jest.mock('../src/services/session', () => ({
  captureScreen: () => mockCapture(),
  describeError: (e: Error) => e.message,
  manualInput: jest.fn(),
  releaseControl: jest.fn(),
  takeControl: jest.fn(),
}));

const textOf = (n: TestInstance | string): string =>
  typeof n === 'string' ? n : n.children.map(textOf).join('');

it('a problem with the picture goes away together with the problem', async () => {
  jest.useFakeTimers();
  store.dispatch({ kind: 'connection', state: 'online' });
  mockCapture.mockRejectedValue(new Error('The PC is locked'));
  const root = createRoot();
  await act(async () => root.render(createElement(ScreenPanel)));
  expect(textOf(root.container)).toContain('The PC is locked');
  mockCapture.mockResolvedValue(undefined);
  await act(async () => jest.advanceTimersByTimeAsync(2_500));
  expect(textOf(root.container)).not.toContain('The PC is locked');
  await act(async () => root.unmount());
  jest.useRealTimers();
});
