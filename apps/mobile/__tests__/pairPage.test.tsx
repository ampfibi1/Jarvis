import { act, createElement } from 'react';
import { createRoot, type TestInstance } from 'test-renderer';

import PairScreen from '../app/pair';
import type { PairTarget } from '../src/features/pairing/pairLink';

const mockRun = jest.fn((_t: PairTarget) => Promise.resolve());
let mockParams: Record<string, string> = {};
jest.mock('expo-router', () => ({
  useRouter: () => ({ replace: jest.fn() }),
  useLocalSearchParams: () => mockParams,
}));
jest.mock('expo-constants', () => ({ __esModule: true, default: { deviceName: 'Pixel' } }));
jest.mock('../src/features/pairing/QrScanner', () => ({ QrScanner: () => null }));
jest.mock('../src/features/pairing/usePair', () => ({
  usePair: () => ({ busy: false, error: null, setError: jest.fn(), run: (t: PairTarget) => mockRun(t) }),
}));

const textOf = (n: TestInstance | string): string =>
  typeof n === 'string' ? n : n.children.map(textOf).join('');

it('a link opened while the pairing page is open already is used, also a second one', async () => {
  const root = createRoot();
  const show = () => act(async () => root.render(createElement(PairScreen)));
  const connect = async () => {
    const hit = root.container.queryAll((i) => typeof i.props.onClick === 'function' && textOf(i).trim() === 'Connect')[0];
    if (!hit) throw new Error(`no Connect in: ${textOf(root.container)}`);
    await act(async () => hit.props.onClick({ stopPropagation: () => undefined }));
  };
  await show();
  expect(textOf(root.container)).toContain('Scan QR code');
  for (const c of ['ABCD2345', 'WXYZ6789']) {
    mockParams = { k: 'A'.repeat(43), c, d: '192.168.1.5:8766' };
    await show();
    await connect();
    expect(mockRun.mock.lastCall?.[0].code).toBe(c);
  }
  await act(async () => root.unmount());
});
