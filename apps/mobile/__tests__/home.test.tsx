import { act, createElement } from 'react';
import { createRoot, type TestInstance } from 'test-renderer';

import HomeScreen from '../app/home';
import { AgentRequestError } from '../src/services/agentClient';
import { MAX_ANSWER_LEN } from '../src/protocol/types';
import { store } from '../src/state/store';
import { approval, ev, task } from './helpers/fixtures';

const mockAnswer = jest.fn((_id: string, _text: string) => Promise.resolve());
const mockSubmit = jest.fn(() => Promise.resolve());
const mockSave = jest.fn((_id: string, _name: string) => Promise.resolve());
const mockRun = jest.fn((_id: number) => Promise.resolve());
const mockTalk = jest.fn(() => Promise.resolve());
const mockEnd = jest.fn(() => Promise.resolve());
const mockSetup = jest.fn(() => Promise.resolve());
const mockStop = jest.fn(() => Promise.resolve());
const mockTask = jest.fn((_type: string, _id: string) => Promise.resolve());

jest.mock('expo-router', () => ({ useRouter: () => ({ push: jest.fn() }), usePathname: () => '/home' }));
jest.mock('../src/features/screen/useLiveScreen', () => ({ useLiveScreen: () => undefined }));
jest.mock('../src/features/voice/useConversation', () => ({
  useConversation: () => {
    const { Animated } = jest.requireActual<typeof import('react-native')>('react-native');
    return { phase: 'off', heard: null, reply: null, error: null, active: false, start: () => mockTalk(), end: () => mockEnd(), level: new Animated.Value(0) };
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
  emergencyStop: () => mockStop(),
  send: jest.fn(),
  saveRoutine: (id: string, name: string) => mockSave(id, name),
  runRoutine: (id: number) => mockRun(id),
  openAiSetup: () => mockSetup(),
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

it('says so when the PC was handed over to another phone, and asks nothing here', async () => {
  await show({ state: 'awaiting_approval' }, [approval()]);
  const status = { control_owner: 'ai' as const, active_task: task({ state: 'awaiting_approval' }), pending_approvals: [approval()] };
  const chosen = (name: string | null) =>
    act(async () =>
      store.dispatch({
        kind: 'event',
        event: ev('status', { ...status, handed_to: name ? { device_id: 'other', name } : null }),
      }),
    );
  expect(screen()).toContain('Approve');
  await chosen('Pixel 9');
  expect(screen()).toContain('Handed over to Pixel 9');
  expect(screen()).not.toContain('Approve');
  await chosen(null);
  expect(screen()).not.toContain('Handed over');
  expect(screen()).toContain('Approve');
});

it('does not cut a long answer without a word', async () => {
  await show({ state: 'needs_user_input', question: 'What should the letter say?' });
  await press('Type an answer');
  const input = () => all((i) => typeof i.props.onChangeText === 'function')[0]!;
  await act(async () => input().props.onChangeText('x'.repeat(MAX_ANSWER_LEN + 1)));
  await press('Send to PC');
  expect(mockAnswer).not.toHaveBeenCalled();
  expect(screen()).toContain(`Too long (${MAX_ANSWER_LEN + 1}/${MAX_ANSWER_LEN} characters)`);
  expect(input().props.value).toHaveLength(MAX_ANSWER_LEN + 1);
});

it('a typed stop ends the conversation too, like the button', async () => {
  await show({ state: 'executing' });
  await press('Type instead');
  const input = all((i) => typeof i.props.onChangeText === 'function')[0]!;
  await act(async () => input.props.onChangeText('stop'));
  await press('Send to PC');
  expect(mockStop).toHaveBeenCalledTimes(1);
  expect(mockEnd).toHaveBeenCalledTimes(1);
});

it('shows what came out of a spoken task when nobody read it out', async () => {
  await show({ source: 'voice', state: 'executing' });
  const over = { source: 'voice' as const, state: 'completed' as const, message: 'Chrome is open.' };
  await act(async () => store.dispatch({ kind: 'event', event: ev('task_updated', { task: task(over) }) }));
  expect(screen()).toContain('open chrome');
  expect(screen()).toContain('Chrome is open.');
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

describe('without AI on the PC', () => {
  const ASK = 'To talk to JARVIS, turn on free AI. It takes about 2 minutes on your PC.';
  const status = (more: object) =>
    act(async () => store.dispatch({ kind: 'event', event: ev('status', { control_owner: 'ai', ...more }) }));
  const type = async (text: string) => {
    await press('Type instead');
    const input = all((i) => typeof i.props.onChangeText === 'function')[0]!;
    await act(async () => input.props.onChangeText(text));
    await press('Send to PC');
  };

  it('offers to turn it on instead of listening, and says when it is on', async () => {
    await show({ state: 'completed' });
    await status({ planner: 'not_configured', can_listen: false });
    expect(screen()).not.toContain(ASK);
    await press('Talk to JARVIS');
    expect(mockTalk).not.toHaveBeenCalled();
    expect(screen()).toContain(ASK);
    await press('Turn on');
    expect(mockSetup).toHaveBeenCalledTimes(1);
    expect(screen()).toContain('Go on at your PC. This closes by itself.');

    await status({ planner: 'configured', can_listen: true });
    expect(screen()).not.toContain(ASK);
    expect(screen()).toContain('You can talk now');
    await press('Talk to JARVIS');
    expect(mockTalk).toHaveBeenCalledTimes(1);
    expect(screen()).not.toContain('You can talk now');
  });

  it('can be put away', async () => {
    await show({ state: 'completed' });
    await status({ planner: 'not_configured', can_listen: false });
    await press('Talk to JARVIS');
    await press('Not now');
    expect(screen()).not.toContain(ASK);
  });

  it('shows the same card for a typed request that needs AI, and keeps the words', async () => {
    await show({ state: 'completed' });
    await status({ planner: 'not_configured', can_listen: false });
    mockSubmit.mockRejectedValueOnce(new AgentRequestError('PLANNER_UNAVAILABLE', 'no key'));
    await type('write a poem');
    expect(screen()).toContain(ASK);
    expect(all((i) => typeof i.props.onChangeText === 'function')[0]!.props.value).toBe('write a poem');
  });

  it('just runs a typed request that needs none', async () => {
    await show({ state: 'completed' });
    await status({ planner: 'not_configured', can_listen: false });
    await type('open notepad');
    expect(mockSubmit).toHaveBeenCalledTimes(1);
    expect(screen()).not.toContain(ASK);
  });

  it('says what to do when the PC cannot open the page', async () => {
    await show({ state: 'completed' });
    await status({ planner: 'not_configured', can_listen: false });
    await press('Talk to JARVIS');
    mockSetup.mockRejectedValueOnce(new AgentRequestError('INVALID_ARGS', 'unknown', ev('error', { code: 'INVALID_ARGS', message: '' })));
    await press('Turn on');
    expect(screen()).toContain('Open the JARVIS window on your PC');
  });
});
