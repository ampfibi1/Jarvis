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
  currentCredential: () => ({ deviceId: 'mine' }),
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

const buttons = () =>
  root.container
    .queryAll((n) => typeof n.props.onClick === 'function')
    .map((n) => (n.props.accessibilityLabel as string | undefined) ?? textOf(n).trim());
const press = (title: string) => {
  const hit = root.container.queryAll(
    (n) => typeof n.props.onClick === 'function' && (textOf(n).trim() === title || n.props.accessibilityLabel === title),
  )[0];
  if (!hit) throw new Error(`no button "${title}" among: ${buttons().join(', ')}`);
  return act(async () => hit.props.onClick({ stopPropagation: () => undefined }));
};
const SHOT = { mime: 'image/jpeg', image_base64: 'aa', width: 1280, height: 720, origin_x: 0, origin_y: 0, scale: 1, monitor: 1 };
async function inControl(status: object = {}) {
  store.dispatch({ kind: 'connection', state: 'online' });
  store.dispatch({ kind: 'event', event: ev('status', { control_owner: 'human', all_keys: true, ...status }) });
  store.dispatch({ kind: 'event', event: ev('screenshot', SHOT) });
  mockInput.mockReset().mockResolvedValue(undefined);
  root = createRoot();
  await act(async () => root.render(createElement(ScreenPanel)));
}
/** Inputs leave 120 ms apart: several of them need more time. */
async function sent(ms = 150) {
  await act(async () => new Promise((r) => setTimeout(r, ms)));
  return mockInput.mock.calls.map((c) => c[0]);
}

it('in control there are five mouse buttons, and no keys until the keyboard is opened', async () => {
  await inControl();
  const five = ['Left click', 'Double click', 'Right click', 'Scroll up', 'Scroll down'];
  expect(buttons().filter((b) => /click|scroll/i.test(b))).toEqual(five);
  for (const gone of ['Enter', 'Backspace', 'Tab', 'Del', '↑', '↓', '←', '→', 'Ctrl', 'Minimize all']) {
    expect(buttons()).not.toContain(gone);
  }
  await press('Keyboard');
  expect(buttons()).toEqual(expect.arrayContaining(['Ctrl', 'Alt', 'Win', 'F1–F12', 'Switch window', 'Minimize all']));
  for (const gone of ['Enter', 'Backspace', 'Tab', 'Del', '↑', '↓', '←', '→']) expect(buttons()).not.toContain(gone);
});

it('the five buttons do what they say, where the pointer is', async () => {
  await inControl();
  for (const b of ['Left click', 'Double click', 'Right click', 'Scroll up']) await press(b);
  await sent(600); // scrolls that wait together are added up
  await press('Scroll down');
  const at = { x: 640, y: 360 };
  expect(await sent(700)).toEqual([
    { tool: 'mouse_click', args: { ...at, button: 'left', count: 1 } },
    { tool: 'mouse_click', args: { ...at, button: 'left', count: 2 } },
    { tool: 'mouse_click', args: { ...at, button: 'right', count: 1 } },
    { tool: 'mouse_scroll', args: { ...at, notches: 3 } },
    { tool: 'mouse_scroll', args: { ...at, notches: -3 } },
  ]);
});

it('the picture does not move with what is under it', async () => {
  await inControl();
  const moving = root.container.queryAll((n) => /ScrollView/.test(String(n.type)));
  expect(moving.length).toBeGreaterThan(0);
  const inside = moving.map(textOf).join('');
  expect(inside).toContain('Left click');
  expect(inside).not.toContain('Give back to AI');
});

it('Alt+Tab, a held key and the Backspace of the phone reach the PC', async () => {
  await inControl();
  await press('Keyboard');
  const box = () => root.container.queryAll((n) => n.props.placeholder === 'Text to type on the PC')[0]!;
  await press('Switch window');
  await press('Ctrl');
  await act(async () => box().props.onChangeText('p'));
  await act(async () => box().props.onKeyPress({ nativeEvent: { key: 'Backspace' } }));
  await act(async () => box().props.onChangeText('a'));
  await act(async () => box().props.onKeyPress({ nativeEvent: { key: 'Backspace' } })); // only its own text
  expect(await sent(600)).toEqual([
    { tool: 'keyboard_hotkey', args: { keys: ['alt', 'tab'] } },
    { tool: 'keyboard_hotkey', args: { keys: ['ctrl', 'p'] } },
    { tool: 'keyboard_press', args: { key: 'backspace' } },
  ]);
});

it('a PC before 0.13 is not sent keys it refuses', async () => {
  await inControl({ all_keys: false });
  await press('Keyboard');
  expect(buttons()).toEqual(expect.arrayContaining(['Esc', 'Copy', 'Paste']));
  for (const unknown of ['Ctrl', 'Win', 'Switch window']) expect(buttons()).not.toContain(unknown);
});

it('after a handover to another phone this one controls nothing', async () => {
  await inControl({ handed_to: { device_id: 'other', name: 'Pixel 9' } });
  expect(buttons()).toEqual([]);
  await act(async () => root.unmount());
  await inControl({ handed_to: { device_id: 'mine', name: 'My phone' } });
  expect(buttons()).toContain('Left click');
});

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
  store.dispatch({ kind: 'event', event: ev('status', { control_owner: 'human', handed_to: null }) });
  mockInput.mockRejectedValue(new Error('No connection'));
  root = createRoot();
  await act(async () => root.render(createElement(ScreenPanel)));
  await press('Keyboard');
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
