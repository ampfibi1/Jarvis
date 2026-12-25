import { act, createElement } from 'react';
import { createRoot, type TestInstance } from 'test-renderer';

import TaskScreen from '../app/task/[id]';
import { store } from '../src/state/store';
import { task } from './helpers/fixtures';

const mockRefresh = jest.fn((_limit?: number) => Promise.resolve(true));
jest.mock('expo-router', () => ({
  useRouter: () => ({ push: jest.fn(), canGoBack: () => true, back: jest.fn() }),
  usePathname: () => '/task/old',
  useLocalSearchParams: () => ({ id: 'old' }),
}));
jest.mock('../src/services/session', () => ({
  currentCredential: () => null,
  refreshTasks: (limit?: number) => mockRefresh(limit),
  describeError: (e: Error) => e.message,
}));

const textOf = (n: TestInstance | string): string => (typeof n === 'string' ? n : n.children.map(textOf).join(''));

async function open() {
  store.dispatch({ kind: 'reset' });
  mockRefresh.mockClear();
  const root = createRoot();
  await act(async () => root.render(createElement(TaskScreen)));
  return { page: () => textOf(root.container), close: () => act(async () => root.unmount()) };
}
const online = () => act(async () => store.dispatch({ kind: 'connection', state: 'online' }));

it('finds an old task after the page was loaded again', async () => {
  const { page, close } = await open(); // before the app is connected
  mockRefresh.mockImplementationOnce(async () => {
    store.dispatch({ kind: 'tasks_loaded', tasks: [task({ task_id: 'old', state: 'completed' })] });
    return true;
  });
  await online();
  expect(mockRefresh).toHaveBeenCalled();
  expect(page()).toContain('open chrome');
  await close();
});

it('says so when there is no such task', async () => {
  const { page, close } = await open();
  expect(page()).not.toContain('Task not found');
  await online();
  expect(page()).toContain('Task not found');
  await close();
});

it('does not call it missing when the PC could not be asked', async () => {
  const { page, close } = await open();
  mockRefresh.mockResolvedValueOnce(false);
  await online();
  expect(page()).not.toContain('Task not found');
  expect(page()).toContain('Could not load this task');
  await close();
});
