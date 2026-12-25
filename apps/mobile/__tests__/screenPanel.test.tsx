import { act, createElement } from 'react';
import { createRoot, type TestInstance } from 'test-renderer';

import { ScreenPanel } from '../src/features/screen/ScreenPanel';
import { store } from '../src/state/store';
import { ev } from './helpers/fixtures';

const mockCapture = jest.fn((): Promise<void> => Promise.resolve());
const mockInput = jest.fn((_p: unknown): Promise<void> => Promise.resolve());
jest.mock('expo-router', () => {
  const { useEffect } = jest.requireActual<typeof import('react')>('react');
  return { useFocusEffect: (f: () => undefined | (() => void)) => useEffect(f, [f]) };
});
jest.mock('../src/services/session', () => ({
  captureScreen: () => mockCapture(),
  describeError: (e: Error) => e.message,
  manualInput: (p: unknown) => mockInput(p),
  releaseControl: jest.fn(),
  takeControl: jest.fn(),
}));

let root: ReturnType<typeof createRoot>;
afterEach(async () => {
  await act(async () => root.unmount()); // it asks for pictures until then
  jest.useRealTimers();
});

const textOf = (n: TestInstance | string): string =>
  typeof n === 'string' ? n : n.children.map(textOf).join('');

it('a problem with the picture goes away together with the problem', async () => {
  jest.useFakeTimers();
  store.dispatch({ kind: 'connection', state: 'online' });
  mockCapture.mockRejectedValue(new Error('The PC is locked'));
  root = createRoot();
  await act(async () => root.render(createElement(ScreenPanel)));
  expect(textOf(root.container)).toContain('The PC is locked');
  mockCapture.mockResolvedValue(undefined);
  await act(async () => jest.advanceTimersByTimeAsync(2_500));
  expect(textOf(root.container)).not.toContain('The PC is locked');
});

it('text that did not reach the PC comes back into its box', async () => {
  store.dispatch({ kind: 'connection', state: 'online' });
  store.dispatch({ kind: 'event', event: ev('control_changed', { owner: 'human', by: null }) });
  mockInput.mockRejectedValue(new Error('No connection'));
  root = createRoot();
  await act(async () => root.render(createElement(ScreenPanel)));
  const box = () => root.container.queryAll((n) => n.props.placeholder === 'Text to type on the PC')[0]!;
  await act(async () => box().props.onChangeText('Dear\r\nRahim\u2028hello'));
  await act(async () => box().props.onSubmitEditing());
  expect(mockInput).toHaveBeenCalledWith({ tool: 'keyboard_type', args: { text: 'Dear Rahim hello' } });
  expect(textOf(root.container)).toContain('No connection');
  expect(box().props.value).toBe('Dear Rahim hello');
  mockInput.mockResolvedValue(undefined);
  await act(async () => new Promise((r) => setTimeout(r, 150)));
  await act(async () => box().props.onSubmitEditing());
  expect(box().props.value).toBe('');
});
