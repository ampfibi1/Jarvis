import { act, createElement } from 'react';
import { createRoot } from 'test-renderer';

import { usePair } from '../src/features/pairing/usePair';

const mockPair = jest.fn(() =>
  Promise.resolve({ device_id: 'd', device_secret: 's', agent_name: 'PC' }),
);
const mockStart = jest.fn();
let mockBlocked = false;
const mockKept = new Map<string, string>();

jest.mock('../src/services/http', () => ({
  ...jest.requireActual<object>('../src/services/http'),
  pair: () => mockPair(),
}));
jest.mock('../src/services/session', () => ({ startSession: (c: unknown) => mockStart(c) }));
jest.mock('../src/services/secureStorage', () => ({
  getItem: (k: string) => Promise.resolve(mockKept.get(k) ?? null),
  setItem: (k: string, v: string) =>
    mockBlocked ? Promise.reject(new Error('SecurityError')) : Promise.resolve(void mockKept.set(k, v)),
  deleteItem: (k: string) => Promise.resolve(void mockKept.delete(k)),
}));

let hook: ReturnType<typeof usePair>;
const onPaired = jest.fn();
function Probe() {
  hook = usePair(onPaired);
  return null;
}

it('does not use up the code when the key cannot be kept', async () => {
  const root = createRoot();
  await act(async () => root.render(createElement(Probe)));
  const target = { baseUrl: 'https://pc.example', code: 'ABCD2345' };

  mockBlocked = true; // a browser that blocks site data
  await act(async () => hook.run(target, 'Pixel', 'Browser'));
  expect(hook.error).toMatch(/cannot keep/);
  expect(hook.error).not.toMatch(/reach your PC/);
  expect(mockPair).not.toHaveBeenCalled();

  mockBlocked = false;
  await act(async () => hook.run(target, 'Pixel', 'Browser'));
  expect(hook.error).toBeNull();
  expect(mockStart).toHaveBeenCalledTimes(1);
  expect(onPaired).toHaveBeenCalledTimes(1);
  expect([...mockKept.keys()]).toEqual(['jarvis.device_credential.v1']);
  await act(async () => root.unmount());
});
