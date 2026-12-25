import { act, createElement } from 'react';
import { createRoot, type TestInstance } from 'test-renderer';

import HomeScreen from '../app/home';
import { store } from '../src/state/store';
import { approval, ev, task } from './helpers/fixtures';

const mockAnswer = jest.fn((_id: string, _text: string) => Promise.resolve());
const mockSubmit = jest.fn(() => Promise.resolve());
const mockSave = jest.fn((_id: string, _name: string) => Promise.resolve());
const mockRun = jest.fn((_id: number) => Promise.resolve());
const mockTask = jest.fn((_type: string, _id: string) => Promise.resolve());

jest.mock('expo-router', () => ({ useRouter: () => ({ push: jest.fn() }), usePathname: () => '/home' }));
jest.mock('../src/features/screen/useLiveScreen', () => ({ useLiveScreen: () => undefined }));
jest.mock('../src/features/voice/useConversation', () => ({
  useConversation: () => {
    const { Animated } = jest.requireActual<typeof import('react-native')>('react-native');
    return { phase: 'off', heard: null, reply: null, error: null, active: false, level: new Animated.Value(0) };
  },
}));
jest.mock('../src/services/session', () => ({
  answerTask: (id: string, t: string) => mockAnswer(id, t),
  submitTask: () => mockSubmit(),
  taskCommand: (t: string, id: string) => mockTask(t, id),
  clockOffset: () => 0,
  currentCredential: () => null,
  respondApproval: jest.fn(),
  describeError: (e: Error) => e.message,
  emergencyStop: jest.fn(),
  send: jest.fn(),
  saveRoutine: (id: string, name: string) => mockSave(id, name),
  runRoutine: (id: number) => mockRun(id),
}));

let root: ReturnType<typeof createRoot>;
const all = (p: (i: TestInstance) => boolean) => root.container.queryAll(p);
const textOf = (n: TestInstance | string): string =>
  typeof n === 'string' ? n : n.children.map(textOf).join('');
const screen = () => textOf(root.container);
const press = (title: string) => {
  const hit = all((i) => typeof i.props.onClick === 'function' && (textOf(i).trim() === title || i.props.accessibilityLabel === title));
  if (hit.length === 0) throw new Error(`no button "${title}" in: ${screen()}`);
  return act(async () => hit[0]!.props.onClick({ stopPropagation: () => undefined }));
};

async function show(over: Parameters<typeof task>[0], approvals: ReturnType<typeof approval>[] = []) {
  store.dispatch({ kind: 'connection', state: 'online' });
  store.dispatch({
    kind: 'event',
    event: ev('hello_ok', { control_owner: 'ai', active_task: task(over), pending_approvals: approvals }),
  });
  root = createRoot();
  await act(async () => root.render(createElement(HomeScreen)));
}
afterEach(async () => {
  await act(async () => root.unmount());
  jest.clearAllMocks();
});

it('shows the question and sends typed text as its answer', async () => {
  await show({ state: 'needs_user_input', question: 'Which project?' });
  expect(screen()).toContain('Which project?');
  await press('Type an answer');
  const input = all((i) => typeof i.props.onChangeText === 'function')[0]!;
  await act(async () => input.props.onChangeText('the second one'));
  await press('Send to PC');
  expect(mockAnswer).toHaveBeenCalledWith(task().task_id, 'the second one');
  expect(mockSubmit).not.toHaveBeenCalled();
});

it('offers Resume and Cancel for a paused task', async () => {
  await show({ state: 'paused', message: 'Paused: the phone disconnected.' });
  expect(screen()).toContain('Paused: the phone disconnected.');
  await press('Resume');
  expect(mockTask).toHaveBeenCalledWith('task.resume', task().task_id);
  await press('Cancel task');
  expect(mockTask).toHaveBeenCalledWith('task.cancel', task().task_id);
});

it('shows an approval that was waiting before the phone connected', async () => {
  await show({ state: 'awaiting_approval' }, [approval()]);
  expect(screen()).toContain('Type the message into ChatGPT');
});

const MORNING = { routine_id: 7, name: 'Morning start', request: 'open mail', steps: ['Open mail'] };

it('saves a finished task as a routine', async () => {
  await show({ state: 'completed', message: 'Mail is open.', can_save: true });
  await press('Save as routine');
  const input = all((i) => typeof i.props.onChangeText === 'function')[0]!;
  await act(async () => input.props.onChangeText(' Morning start '));
  await press('Save');
  expect(mockSave).toHaveBeenCalledWith(task().task_id, 'Morning start');
  expect(screen()).toContain('Saved.');
});

it('does not offer it for a task that cannot be repeated', async () => {
  await show({ state: 'completed', message: 'It is ten.', can_save: false });
  expect(screen()).not.toContain('Save as routine');
});

it('runs a saved routine with one tap, but not while a task is running', async () => {
  store.dispatch({ kind: 'routines_loaded', routines: [MORNING] });
  await show({ state: 'completed' });
  await press('Morning start');
  expect(mockRun).toHaveBeenCalledWith(7);
  await act(async () =>
    store.dispatch({ kind: 'event', event: ev('task_updated', { task: task({ state: 'executing' }) }) }),
  );
  expect(screen()).not.toContain('Morning start');
});
