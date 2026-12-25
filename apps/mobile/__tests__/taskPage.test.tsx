import { act, createElement } from 'react';
import { createRoot } from 'test-renderer';

import TaskScreen from '../app/task/[id]';
import { store } from '../src/state/store';
import { ev, task } from './helpers/fixtures';

jest.mock('expo-router', () => ({
  useRouter: () => ({ push: jest.fn(), canGoBack: () => true, back: jest.fn() }),
  usePathname: () => '/task/old',
  useLocalSearchParams: () => ({ id: 'old' }),
}));
jest.mock('../src/services/session', () => ({
  currentCredential: () => null,
  refreshTasks: jest.fn(),
  describeError: (e: Error) => e.message,
}));

it('looking at an old task does not lose the one that runs', async () => {
  store.dispatch({ kind: 'tasks_loaded', tasks: [task({ task_id: 'old', state: 'completed' })] });
  store.dispatch({ kind: 'event', event: ev('task_created', { task: task({ task_id: 'now' }) }) });
  const root = createRoot();
  await act(async () => root.render(createElement(TaskScreen)));
  expect(store.getState().currentTaskId).toBe('now');
  await act(async () => root.unmount());
});
