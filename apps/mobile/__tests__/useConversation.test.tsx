import { act, createElement } from 'react';
import { createRoot } from 'test-renderer';

import { useConversation } from '../src/features/voice/useConversation';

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
const mockVoice = jest.fn();
const mockSpeak = jest.fn((_t: string, o: { onDone: () => void }) => o.onDone());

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
jest.mock('../src/services/http', () => ({ transcribe: () => mockTranscribe() }));
jest.mock('../src/services/credentials', () => ({ authHeader: () => 'x' }));
jest.mock('../src/services/upload', () => ({
  deleteFile: () => Promise.resolve(),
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
