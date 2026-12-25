import { act, createElement } from 'react';
import { createRoot, type TestInstance } from 'test-renderer';

import { PairForm } from '../src/features/pairing/PairForm.web';
import type { PairTarget } from '../src/features/pairing/pairLink';

const RELAY = 'https://relay.example.com';
const mockRun = jest.fn((_t: PairTarget) => Promise.resolve());
let mockFound: (t: PairTarget | 'old') => void = () => undefined;
let mockWay: string | null = null;
jest.mock('../src/features/pairing/QrScanner', () => ({
  QrScanner: ({ onFound }: { onFound: typeof mockFound }) => {
    mockFound = onFound;
    return null;
  },
}));
jest.mock('../src/features/install/install', () => ({ useInstallWay: () => mockWay }));
jest.mock('../src/services/http', () => ({ checkReachable: () => Promise.resolve(false) }));
jest.mock('../src/features/pairing/usePair', () => ({
  usePair: () => {
    const [error, setError] = jest.requireActual<typeof import('react')>('react').useState<string | null>(null);
    return { busy: false, error, setError, run: (t: PairTarget) => mockRun(t) };
  },
}));

const textOf = (n: TestInstance | string): string => (typeof n === 'string' ? n : n.children.map(textOf).join(''));
const root = createRoot();
const press = async (label: string) => {
  const hit = root.container.queryAll((i) => typeof i.props.onClick === 'function' && textOf(i).trim() === label)[0];
  if (!hit) throw new Error(`no ${label} in: ${textOf(root.container)}`);
  await act(async () => hit.props.onClick({ stopPropagation: () => undefined }));
};
const target = (relay: string): PairTarget => ({
  baseUrl: 'link',
  code: 'ABCD2345',
  link: { key: 'A'.repeat(43), relay, room: 'r', direct: [] } as PairTarget['link'],
});
let n = 0;
const open = async (hash: string) => {
  Object.assign(globalThis, {
    window: {
      location: { hash, origin: RELAY, pathname: '/pair' },
      history: { state: null, replaceState: () => undefined },
      addEventListener: () => undefined,
      removeEventListener: () => undefined,
    },
  });
  await act(async () => root.render(createElement(PairForm, { onPaired: () => undefined, key: n++ })));
};

afterEach(() => mockRun.mockClear());

it('an icon on the Home Screen has no code: it scans one itself', async () => {
  await open('');
  await press('Scan QR code');
  await act(async () => mockFound(target(RELAY)));
  expect(mockRun).toHaveBeenCalledWith(target(RELAY));
});

it('a code of another relay is refused with a way out', async () => {
  await open('');
  await press('Scan QR code');
  await act(async () => mockFound(target('https://other.example.com')));
  expect(mockRun).not.toHaveBeenCalled();
  expect(textOf(root.container)).toContain('belongs to another address');
});

it('an iPhone is told how to get the icon before the code is used', async () => {
  const hash = `#k=${'A'.repeat(43)}&c=ABCD2345&i=${'b'.repeat(22)}`;
  await open(hash);
  expect(textOf(root.container)).not.toContain('Add to Home Screen');
  mockWay = 'share';
  await open(hash);
  expect(textOf(root.container)).toContain('Add to Home Screen');
});
