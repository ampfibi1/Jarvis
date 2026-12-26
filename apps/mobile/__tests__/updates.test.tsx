import { act, createElement, type ComponentType } from 'react';
import { AppState, Linking } from 'react-native';
import { createRoot, type TestInstance } from 'test-renderer';

import { useAppUpdates } from '../src/features/updates/appUpdate';
import { AWAY_MS, bigUpdate, LATEST, LOOK_MS } from '../src/features/updates/newer';
import { AppVersionRow, UpdateCard } from '../src/features/updates/UpdateCard';
import { store } from '../src/state/store';

const mockUpdates = {
  isEnabled: true,
  runtimeVersion: '1',
  pending: false,
  checkForUpdateAsync: jest.fn(async () => ({ isAvailable: true })),
  fetchUpdateAsync: jest.fn(async () => ({ isNew: true })),
  reloadAsync: jest.fn(async () => undefined),
};
jest.mock('expo-updates', () => ({
  get isEnabled() {
    return mockUpdates.isEnabled;
  },
  runtimeVersion: '1',
  useUpdates: () => ({ isUpdatePending: mockUpdates.pending }),
  checkForUpdateAsync: () => mockUpdates.checkForUpdateAsync(),
  fetchUpdateAsync: () => mockUpdates.fetchUpdateAsync(),
  reloadAsync: () => mockUpdates.reloadAsync(),
}));

const URL_ = 'https://github.com/ampfibi1/Jarvis/releases/latest/download/JARVIS-Android.apk';
const NEW = { version: '0.15.0', runtime: '2', url: URL_ };

const textOf = (n: TestInstance | string): string =>
  typeof n === 'string' ? n : n.children.map(textOf).join('');

let change: (s: string) => void = () => undefined;
let now = 0;
beforeEach(() => {
  jest.clearAllMocks();
  mockUpdates.pending = false;
  mockUpdates.isEnabled = true;
  now = 1_000_000;
  jest.spyOn(Date, 'now').mockImplementation(() => now);
  jest.spyOn(AppState, 'addEventListener').mockImplementation(((_: string, f: (s: string) => void) => {
    change = f;
    return { remove: () => undefined };
  }) as never);
  global.fetch = jest.fn(async () => ({ ok: true, json: async () => NEW })) as never;
});

async function show(what: ComponentType) {
  const root = createRoot();
  await act(async () => root.render(createElement(what)));
  return root;
}
function Keeper() {
  useAppUpdates();
  return null;
}

describe('a version that has to be installed', () => {
  it('is one with newer Android parts', () => {
    expect(bigUpdate(NEW, '1')).toEqual({ version: '0.15.0', url: URL_ });
    expect(bigUpdate(NEW, '2')).toBeNull();
    expect(bigUpdate(NEW, null)).toBeNull();
  });

  it.each([
    [null],
    ['text'],
    [{ ...NEW, url: 'https://evil.example/JARVIS.apk' }],
    [{ ...NEW, url: 'https://github.com/evil/Jarvis/releases/x.apk' }],
    [{ ...NEW, version: '<b>1</b>' }],
    [{ ...NEW, runtime: 'x' }],
  ])('is nothing else the server may say', (answer) => {
    expect(bigUpdate(answer, '1')).toBeNull();
  });

  it('shows a button that opens the download', async () => {
    await show(Keeper);
    expect(global.fetch).toHaveBeenCalledWith(LATEST, expect.anything());
    const open = jest.spyOn(Linking, 'openURL').mockImplementation((async () => true) as never);
    const card = await show(UpdateCard);
    expect(textOf(card.container)).toContain('JARVIS 0.15.0 is here');
    const [button] = card.container.queryAll((n) => n.props.accessibilityLabel === 'Update' || textOf(n) === 'Update');
    let node: TestInstance | null = button ?? null;
    while (node && !node.props.onClick) node = node.parent;
    await act(async () => node?.props.onClick({ stopPropagation: () => undefined }));
    expect(open).toHaveBeenCalledWith(URL_);
    expect(textOf((await show(AppVersionRow)).container)).toContain('Update');
  });
});

describe('a small one', () => {
  it('is fetched without a question', async () => {
    await show(Keeper);
    expect(mockUpdates.fetchUpdateAsync).toHaveBeenCalledTimes(1);
  });

  it('starts when the user comes back after a while, but not during a task', async () => {
    mockUpdates.pending = true;
    await show(Keeper);
    const comesBackAfter = async (ms: number) => {
      await act(async () => change('background'));
      now += ms;
      await act(async () => change('active'));
    };
    await comesBackAfter(1000);
    expect(mockUpdates.reloadAsync).not.toHaveBeenCalled();
    const status = { active_task: { state: 'executing' } };
    jest.spyOn(store, 'getState').mockReturnValue({ ...store.getState(), status } as never);
    await comesBackAfter(AWAY_MS + 1);
    expect(mockUpdates.reloadAsync).not.toHaveBeenCalled();
    const done = { active_task: { state: 'completed' } };
    jest.spyOn(store, 'getState').mockReturnValue({ ...store.getState(), status: done } as never);
    await comesBackAfter(AWAY_MS + 1);
    expect(mockUpdates.reloadAsync).toHaveBeenCalledTimes(1);
  });

  it('is looked for again after some hours, and never when updates are off', async () => {
    await show(Keeper);
    now += LOOK_MS + 1;
    await act(async () => change('active'));
    expect(mockUpdates.checkForUpdateAsync).toHaveBeenCalledTimes(2);
    mockUpdates.isEnabled = false;
    await show(Keeper);
    expect(mockUpdates.checkForUpdateAsync).toHaveBeenCalledTimes(2);
  });
});
