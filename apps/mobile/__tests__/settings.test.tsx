import { act, createElement } from 'react';
import { createRoot, type TestInstance } from 'test-renderer';

import SettingsScreen from '../app/settings';
import { unpair } from '../src/services/session';
import { store } from '../src/state/store';
import { setDialogHost, type Dialog } from '../src/ui/dialog';

const mockReplace = jest.fn();
jest.mock('expo-router', () => ({
  useRouter: () => ({ push: jest.fn(), replace: mockReplace }),
  usePathname: () => '/settings',
}));
jest.mock('../src/features/voice/ears', () => ({ earsThere: () => true }));
jest.mock('../src/services/session', () => {
  const { store: s } = jest.requireActual<typeof import('../src/state/store')>('../src/state/store');
  return {
    currentCredential: () => null,
    describeError: (e: Error) => e.message,
    describeRoute: () => (s.getState().connection === 'online' ? 'Directly over your Wi-Fi' : 'no way'),
    reconnectNow: jest.fn(),
    send: jest.fn(),
    unpair: jest.fn(),
  };
});

const textOf = (n: TestInstance | string): string =>
  typeof n === 'string' ? n : n.children.map(textOf).join('');

it('does not show a way to the PC that is gone', async () => {
  store.dispatch({ kind: 'connection', state: 'online' });
  const root = createRoot();
  await act(async () => root.render(createElement(SettingsScreen)));
  expect(textOf(root.container)).toContain('Directly over your Wi-Fi');
  await act(async () => store.dispatch({ kind: 'connection', state: 'offline' }));
  expect(textOf(root.container)).not.toContain('Directly over your Wi-Fi');
  await act(async () => root.unmount());
});

it('leaves the PC also when the key cannot be deleted, and says so', async () => {
  jest.mocked(unpair).mockRejectedValue(new Error('the key store is locked'));
  const shown: Dialog[] = [];
  setDialogHost((d) => shown.push(d));
  const root = createRoot();
  await act(async () => root.render(createElement(SettingsScreen)));
  const [button] = root.container.queryAll(
    (n) => typeof n.props.onClick === 'function' && n.props.accessibilityLabel === 'Unpair',
  );
  await act(async () => button!.props.onClick({ stopPropagation: () => undefined }));
  expect(shown.map((d) => d.action)).toEqual(['Unpair']);
  await act(async () => shown[0]?.onYes?.());
  expect(shown[1]).toEqual({ title: 'The key could not be deleted', message: 'the key store is locked' });
  expect(mockReplace).toHaveBeenCalledWith('/pair');
  setDialogHost(null);
  await act(async () => root.unmount());
});

it('turns the whole page into the language that was picked, and back', async () => {
  const root = createRoot();
  await act(async () => root.render(createElement(SettingsScreen)));
  const pick = (name: string) =>
    act(async () => {
      const [row] = root.container.queryAll(
        (n) => typeof n.props.onClick === 'function' && n.props.accessibilityLabel === name,
      );
      await row!.props.onClick({ stopPropagation: () => undefined });
    });
  await pick('Español');
  expect(textOf(root.container)).toContain('Este dispositivo');
  expect(textOf(root.container)).not.toContain('This device');
  await pick('हिन्दी');
  expect(textOf(root.container)).toContain('यह डिवाइस');
  await pick('अपने-आप');
  expect(textOf(root.container)).toContain('This device');
  await act(async () => root.unmount());
});
