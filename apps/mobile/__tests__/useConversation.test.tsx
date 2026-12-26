import { act, createElement } from 'react';
import { createRoot } from 'test-renderer';

import { useConversation } from '../src/features/voice/useConversation';
import { store } from '../src/state/store';
import { ev, task } from './helpers/fixtures';

const mockRec = {
  uri: 'file:///rec.m4a',
  running: false,
  level: -10,
  prepare: () => Promise.resolve() as Promise<void>,
  prepareToRecordAsync: jest.fn((): Promise<void> => mockRec.prepare()),
  record: jest.fn(() => {
    mockRec.running = true;
  }),
  stop: jest.fn(() => {
    mockRec.running = false;
    return Promise.resolve();
  }),
  getStatus: () => ({ metering: mockRec.level }),
};
const mockTranscribe = jest.fn();
const mockSubmit = jest.fn();
const mockStop = jest.fn(() => Promise.resolve());
const mockDelete = jest.fn((_uri: string) => Promise.resolve());
const mockVoice = jest.fn();
const mockSpeak = jest.fn((_t: string, o: { onDone: () => void; onStart?: () => void }): void => o.onDone());

jest.mock('expo-audio', () => ({
  RecordingPresets: { HIGH_QUALITY: {} },
  AudioQuality: {},
  IOSOutputFormat: {},
  requestRecordingPermissionsAsync: () => Promise.resolve({ granted: true }),
  setAudioModeAsync: () => Promise.resolve(),
  useAudioRecorder: () => mockRec,
}));
jest.mock('expo-speech', () => ({
  speak: (t: string, o: { onDone: () => void }) => mockSpeak(t, o),
  stop: () => Promise.resolve(),
}));
jest.mock('../src/features/voice/ears', () => ({ earsThere: () => false }));
jest.mock('../src/services/http', () => ({ transcribe: () => mockTranscribe() }));
jest.mock('../src/services/credentials', () => ({ authHeader: () => 'x' }));
jest.mock('../src/services/upload', () => ({
  deleteFile: (uri: string) => mockDelete(uri),
  fileSize: () => Promise.resolve(100),
  nativeUploader: jest.fn(),
}));
jest.mock('../src/services/session', () => ({
  answerTask: jest.fn(),
  currentCredential: () => ({ baseUrl: 'https://pc' }),
  describeError: (e: Error) => e.message,
  emergencyStop: () => mockStop(),
  showVoice: (v: string) => mockVoice(v),
  submitTask: (t: string) => mockSubmit(t),
}));

let hook: ReturnType<typeof useConversation>;
function Probe() {
  hook = useConversation();
  return null;
}

const wait = (ms: number) => act(async () => jest.advanceTimersByTimeAsync(ms));
/** Speak for a second, then stay quiet long enough to end the sentence. */
async function sayAloud() {
  mockRec.level = -10;
  await wait(1_500);
  mockRec.level = -80;
  await wait(4_000);
}

let root: ReturnType<typeof createRoot>;
beforeEach(async () => {
  jest.useFakeTimers();
  jest.clearAllMocks();
  store.dispatch({ kind: 'reset' });
  mockRec.running = false;
  mockRec.level = -80;
  mockRec.prepare = () => Promise.resolve();
  mockSubmit.mockResolvedValue({ type: 'task_created', payload: { task: { task_id: 't1' } } });
  root = createRoot();
  await act(async () => root.render(createElement(Probe)));
});
afterEach(async () => {
  await act(async () => root.unmount());
  jest.useRealTimers();
});

it('turns speech into a task', async () => {
  mockTranscribe.mockResolvedValue({ text: 'open notepad', language: 'en' });
  await act(async () => hook.start());
  expect(hook.phase).toBe('listening');
  await sayAloud();
  expect(mockSubmit).toHaveBeenCalledWith('open notepad');
  expect(hook.phase).toBe('working');
  expect(mockRec.running).toBe(false);
});

it('does not start a task when the user ended while it was thinking', async () => {
  let finish: (v: unknown) => void = () => undefined;
  mockTranscribe.mockReturnValue(new Promise((r) => (finish = r)));
  await act(async () => hook.start());
  await sayAloud();
  expect(hook.phase).toBe('thinking');
  await act(async () => hook.end());
  await act(async () => finish({ text: 'open notepad', language: 'en' }));
  expect(mockSubmit).not.toHaveBeenCalled();
  expect(hook.phase).toBe('off');
});

it('turns the microphone off when ended while it was still starting', async () => {
  let ready: () => void = () => undefined;
  mockRec.prepare = () => new Promise<void>((r) => (ready = r));
  await act(async () => {
    void hook.start();
  });
  await wait(10);
  await act(async () => {
    void hook.end();
  });
  await act(async () => ready());
  await wait(100);
  expect(mockRec.running).toBe(false);
  expect(hook.phase).toBe('off');
});

it('ends after a spoken stop instead of listening again', async () => {
  mockTranscribe.mockResolvedValue({ text: 'stop', language: 'en' });
  await act(async () => hook.start());
  await sayAloud();
  expect(mockStop).toHaveBeenCalledTimes(1);
  expect(hook.phase).toBe('off');
  expect(mockRec.running).toBe(false);
});

it('keeps the reason on screen after a failure and listens again', async () => {
  mockTranscribe.mockRejectedValue(new Error('Gemini is overloaded'));
  await act(async () => hook.start());
  await sayAloud();
  expect(hook.error).toBe('Gemini is overloaded');
  expect(hook.phase).toBe('listening');
});

it('turns off after a long silence', async () => {
  await act(async () => hook.start());
  await wait(20_000);
  expect(hook.phase).toBe('off');
  expect(mockRec.running).toBe(false);
  expect(mockTranscribe).not.toHaveBeenCalled();
});

it('lets the bar on the PC listen along', async () => {
  mockVoice.mockClear();
  let heard: (r: unknown) => void = () => undefined;
  mockTranscribe.mockReturnValue(new Promise((r) => (heard = r)));
  mockSubmit.mockResolvedValue({ type: 'task_created', payload: { task: { task_id: 't1' } } });
  await act(async () => hook.start());
  expect(mockVoice.mock.calls).toEqual([['listening']]);
  await sayAloud();
  expect(mockVoice.mock.calls).toEqual([['listening'], ['thinking']]);
  await act(async () => heard({ text: 'open notepad', language: 'en' }));
  expect(mockVoice.mock.calls).toEqual([['listening'], ['thinking'], ['off']]);
});

describe('the words on the screen', () => {
  const happens = (type: 'task_created' | 'task_updated', over: Parameters<typeof task>[0]) =>
    act(async () => store.dispatch({ kind: 'event', event: ev(type, { task: task(over) }) }));
  const spoken = { task_id: 't1', source: 'voice' as const };

  async function askAloud() {
    mockTranscribe.mockResolvedValue({ text: 'open notepad', language: 'en' });
    await act(async () => hook.start());
    await sayAloud();
    await happens('task_created', spoken);
  }

  it('go away when a typed task or a routine starts', async () => {
    await askAloud();
    await happens('task_updated', { ...spoken, state: 'completed', message: 'Notepad is open.' });
    expect([hook.heard, hook.reply]).toEqual(['open notepad', 'Notepad is open.']);
    await act(async () => hook.end());
    expect(hook.reply).toBe('Notepad is open.');
    await happens('task_created', { task_id: 't2', source: 'text' });
    expect([hook.heard, hook.reply]).toEqual([null, null]);
  });

  it('are not an old answer below a new request', async () => {
    await askAloud();
    await happens('task_updated', { ...spoken, state: 'completed', message: 'Notepad is open.' });
    mockTranscribe.mockResolvedValue({ text: 'close it', language: 'en' });
    await sayAloud();
    expect([hook.heard, hook.reply]).toEqual(['close it', null]);
  });

  it('are not a question that was answered by typing', async () => {
    await askAloud();
    await happens('task_updated', { ...spoken, state: 'needs_user_input', question: 'Which one?' });
    expect(hook.reply).toBe('Which one?');
    await act(async () => hook.end());
    await happens('task_updated', { ...spoken, state: 'completed', message: 'Done.' });
    expect([hook.heard, hook.reply]).toEqual(['open notepad', null]);
  });
});

describe('without a working voice', () => {
  const normal = mockSpeak.getMockImplementation()!;
  afterEach(() => void mockSpeak.mockImplementation(normal));

  it('goes on listening when the device never says anything', async () => {
    mockSpeak.mockImplementation(() => undefined); // no voices, or an app's own browser
    mockTranscribe.mockRejectedValue(new Error('Gemini is overloaded'));
    await act(async () => hook.start());
    await sayAloud();
    expect(hook.phase).toBe('speaking');
    await wait(6_000);
    expect(hook.phase).toBe('listening');
    expect(hook.error).toBe('Gemini is overloaded');
  });

  it('does not wait for ever for the end of a long answer', async () => {
    // Chrome can fall silent in the middle without telling.
    mockSpeak.mockImplementation((_t, o) => o.onStart?.());
    mockTranscribe.mockRejectedValue(new Error('x'.repeat(100)));
    await act(async () => hook.start());
    await sayAloud();
    await wait(15_000); // still talking, as far as anybody knows
    expect(hook.phase).toBe('speaking');
    await wait(30_000);
    expect(hook.phase).not.toBe('speaking');
  });
});

it.each(['ended', 'quiet'])('leaves no recording on the phone (%s)', async (how) => {
  await act(async () => hook.start());
  expect(mockDelete).not.toHaveBeenCalled();
  if (how === 'ended') await act(async () => hook.end());
  else await wait(16_000); // nobody said anything
  expect(hook.phase).toBe('off');
  expect(mockRec.running).toBe(false);
  expect(mockDelete).toHaveBeenCalledTimes(1);
  expect(mockDelete).toHaveBeenCalledWith('file:///rec.m4a');
});
