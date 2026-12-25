import { act, createElement } from 'react';
import { createRoot, type TestInstance } from 'test-renderer';

import SettingsScreen from '../app/settings';
import { store } from '../src/state/store';

jest.mock('expo-router', () => ({
  useRouter: () => ({ push: jest.fn(), replace: jest.fn() }),
  usePathname: () => '/settings',
}));
jest.mock('../src/services/session', () => {
  const { store: s } = jest.requireActual<typeof import('../src/state/store')>('../src/state/store');
  return {
    currentCredential: () => null,
    describeError: (e: Error) => e.message,
    describeRoute: () => (s.getState().connection === 'online' ? 'Directly over your Wi-Fi' : 'no way'),
    reconnectNow: jest.fn(),
    send: jest.fn(),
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
