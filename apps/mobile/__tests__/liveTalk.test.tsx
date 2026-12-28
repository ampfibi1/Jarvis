import { act, createElement } from 'react';
import { createRoot } from 'test-renderer';

import type { RawEvents } from '../src/features/voice/live';
import { useConversation } from '../src/features/voice/useConversation';
import { AgentRequestError } from '../src/services/agentClient';
import { store } from '../src/state/store';
import { approval, ev, task } from './helpers/fixtures';

/** The speech recognition of the phone: `ears` is the one that listens now. */
let mockEars: (RawEvents & { language: string }) | null = null;
const mockOpened = jest.fn();
jest.mock('../src/features/voice/ears', () => ({
  BEEPS: false,
  earsThere: () => true,
  mayListen: () => Promise.resolve(true),
  startEars: (language: string, on: RawEvents) => {
    const mine = { ...on, language };
    mockEars = mine;
    mockOpened();
    return {
      stop: () => {
        if (mockEars === mine) mockEars = null;
      },
    };
  },
}));
const mockRecord = jest.fn();
jest.mock('expo-audio', () => ({
  RecordingPresets: { HIGH_QUALITY: {} },
  AudioQuality: {},
  IOSOutputFormat: {},
  requestRecordingPermissionsAsync: () => Promise.resolve({ granted: true }),
  setAudioModeAsync: () => Promise.resolve(),
  useAudioRecorder: () => ({
    uri: null,
    prepareToRecordAsync: () => Promise.resolve(),
    record: mockRecord,
    stop: () => Promise.resolve(),
    getStatus: () => ({ metering: -60 }),
  }),
}));
/** What is read out, and the end of it. */
let mockSaying: { text: string; done: () => void } | null = null;
const mockSpoken: string[] = [];
jest.mock('expo-speech', () => ({
  speak: (text: string, o: { onDone: () => void; onStart?: () => void }) => {
    if (!text.trim()) return;
    mockSpoken.push(text);
    mockSaying = { text, done: o.onDone };
    o.onStart?.();
  },
  stop: () => {
    mockSaying = null;
    return Promise.resolve();
  },
}));
const mockSubmit = jest.fn();
const mockSay = jest.fn();
const mockTask = jest.fn();
const mockStop = jest.fn(() => Promise.resolve());
jest.mock('../src/services/http', () => ({ transcribe: jest.fn() }));
jest.mock('../src/services/credentials', () => ({ authHeader: () => 'x' }));
jest.mock('../src/services/upload', () => ({ deleteFile: jest.fn(), fileSize: jest.fn(), nativeUploader: jest.fn() }));
jest.mock('../src/services/session', () => ({
  answerTask: jest.fn(),
  currentCredential: () => ({ baseUrl: 'https://pc' }),
  describeError: (e: Error) => e.message,
  emergencyStop: () => mockStop(),
  sayToTask: (id: string, text: string) => mockSay(id, text),
  showVoice: jest.fn(),
  submitTask: (t: string, _s: string, language: string) => mockSubmit(t, language),
  taskCommand: (type: string, id: string) => mockTask(type, id),
}));
let mockKey = false;
const mockAsk = jest.fn();
jest.mock('../src/features/ai/phoneAi', () => ({
  ...jest.requireActual<object>('../src/features/ai/phoneAi'),
  phoneService: () => (mockKey ? 'gemini' : null),
  askPhoneAi: (...a: unknown[]) => mockAsk(...a),
}));

let hook: ReturnType<typeof useConversation>;
function Probe() {
  hook = useConversation();
  return null;
}
const wait = (ms: number) => act(async () => jest.advanceTimersByTimeAsync(ms));
const hearWords = (...parts: string[]) =>
  act(async () => {
    for (const p of parts) mockEars!.words(p, false);
  });
const sentence = async (...parts: string[]) => {
  await hearWords(...parts);
  await wait(1_200);
};
const spoken = { task_id: 't1', source: 'voice' as const };
const happens = (type: 'task_created' | 'task_updated', over: Parameters<typeof task>[0]) =>
  act(async () => store.dispatch({ kind: 'event', event: ev(type, { task: task(over) }) }));

let root: ReturnType<typeof createRoot>;
beforeEach(async () => {
  jest.useFakeTimers();
  jest.clearAllMocks();
  store.dispatch({ kind: 'reset' });
  store.dispatch({ kind: 'event', event: ev('hello_ok', { control_owner: 'ai', can_interrupt: true }) });
  mockEars = null;
  mockSaying = null;
  mockSpoken.length = 0;
  mockKey = false;
  mockSubmit.mockResolvedValue({ type: 'task_created', payload: { task: { task_id: 't1' } } });
  mockTask.mockResolvedValue({});
  mockSay.mockResolvedValue({});
  root = createRoot();
  await act(async () => root.render(createElement(Probe)));
  await act(async () => hook.start());
});
afterEach(async () => {
  await act(async () => root.unmount());
  jest.useRealTimers();
});

/** A spoken task that JARVIS is working on. */
async function working() {
  await sentence('open chrome and look for a flight');
  await happens('task_created', { ...spoken, state: 'executing' });
  expect(hook.phase).toBe('working');
}

it('shows the words while they are spoken and sends the sentence right after', async () => {
  expect(hook.phase).toBe('listening');
  await hearWords('open');
  expect([hook.phase, hook.words]).toEqual(['hearing', 'open']);
  await hearWords('open note', 'open notepad');
  expect(hook.words).toBe('open notepad');
  expect(mockSubmit).not.toHaveBeenCalled();
  await wait(1_200);
  expect(mockSubmit).toHaveBeenCalledWith('open notepad', 'en');
  expect([hook.words, hook.heard, hook.phase]).toEqual([null, 'open notepad', 'working']);
  expect(mockRecord).not.toHaveBeenCalled();
});

it('does not cut a sentence with a short pause in it', async () => {
  await hearWords('open notepad');
  await wait(800);
  await hearWords('open notepad and write hello');
  await wait(800);
  expect(mockSubmit).not.toHaveBeenCalled();
  await wait(400);
  expect(mockSubmit).toHaveBeenCalledWith('open notepad and write hello', 'en');
});

it('goes on listening when the phone stops by itself, for 15 seconds', async () => {
  await wait(5_000);
  await act(async () => mockEars!.end('no-speech'));
  await wait(400);
  expect(mockEars).not.toBeNull();
  expect(hook.phase).toBe('listening');
  await wait(10_000);
  expect(hook.phase).toBe('off');
  expect(mockEars).toBeNull();
});

it('records instead when the phone cannot do it', async () => {
  await act(async () => mockEars!.end('service-not-allowed'));
  await wait(10);
  expect(mockRecord).toHaveBeenCalledTimes(1);
  expect(hook.phase).toBe('listening');
});

it('records instead when the ears close at once every time', async () => {
  for (let i = 0; i < 4; i++) {
    await act(async () => mockEars?.end(null));
    await wait(320);
  }
  expect(mockRecord).toHaveBeenCalledTimes(1);
});

describe('talking over JARVIS', () => {
  it('stops the work at the first word and goes on with the new words', async () => {
    await working();
    await hearWords('no');
    expect(mockTask).toHaveBeenCalledWith('task.pause', 't1');
    expect(hook.phase).toBe('hearing');
    await hearWords('no use firefox');
    await wait(1_200);
    expect(mockSay).toHaveBeenCalledWith('t1', 'no use firefox');
    expect(mockSubmit).toHaveBeenCalledTimes(1);
    expect(hook.phase).toBe('working');
    // And once more, as often as one likes.
    await wait(400);
    await hearWords('wait');
    expect(hook.phase).toBe('hearing');
  });

  it('stops its voice, and its own words do not count', async () => {
    await working();
    await happens('task_updated', { ...spoken, state: 'completed', message: 'The cheapest flight leaves at nine.' });
    expect([hook.phase, mockSaying?.text]).toEqual(['speaking', 'The cheapest flight leaves at nine.']);
    await hearWords('the cheapest', 'the cheapest flight leaves');
    expect(hook.phase).toBe('speaking');
    await hearWords('the cheapest flight leaves book it for tomorrow please');
    expect(mockSaying).toBeNull();
    expect(hook.words).toBe('book it for tomorrow please');
    await wait(1_200);
    expect(mockSubmit).toHaveBeenLastCalledWith('book it for tomorrow please', 'en');
  });

  it('a tap does the same, and without a word the work goes on', async () => {
    await working();
    await act(async () => hook.tap());
    expect(mockTask).toHaveBeenLastCalledWith('task.pause', 't1');
    expect(hook.phase).toBe('listening');
    await happens('task_updated', { ...spoken, state: 'paused' });
    await wait(8_100);
    expect(mockTask).toHaveBeenLastCalledWith('task.resume', 't1');
    expect(hook.phase).toBe('working');
  });

  it('a second tap ends the conversation, but not the work', async () => {
    await working();
    await act(async () => hook.tap());
    await act(async () => hook.tap());
    expect(hook.phase).toBe('off');
    expect(mockTask.mock.calls).toEqual([['task.pause', 't1'], ['task.resume', 't1']]);
  });

  it('a spoken stop stops everything', async () => {
    await working();
    await sentence('stop');
    expect(mockStop).toHaveBeenCalledTimes(1);
    expect(mockSay).not.toHaveBeenCalled();
  });

  it('a spoken yes is no OK, and does not throw away what waits for it', async () => {
    await working();
    await happens('task_updated', { ...spoken, state: 'awaiting_approval' });
    await act(async () =>
      store.dispatch({ kind: 'event', event: ev('approval_requested', { approval: { ...approval(), task_id: 't1' } }) }),
    );
    await act(async () => mockSaying!.done());
    expect(hook.phase).toBe('approval');
    const before = mockSpoken.length;
    await sentence('yes');
    expect(mockSay).not.toHaveBeenCalled();
    expect(mockSpoken.length).toBe(before + 1); // it says again what is to be tapped
  });

  it('begins anew when the task was finished just then', async () => {
    await working();
    mockSay.mockRejectedValue(new AgentRequestError('TASK_NOT_FOUND', 'task already finished'));
    await sentence('and what about trains');
    expect(mockSubmit).toHaveBeenLastCalledWith('and what about trains', 'en');
  });

  it('makes room on a PC that does not know it yet', async () => {
    store.dispatch({ kind: 'event', event: ev('hello_ok', { control_owner: 'ai', can_interrupt: false }) });
    await working();
    mockSubmit.mockRejectedValueOnce(new AgentRequestError('BUSY', 'busy'));
    await sentence('open the calculator');
    await wait(400);
    expect(mockTask).toHaveBeenCalledWith('task.cancel', 't1');
    expect(mockSubmit).toHaveBeenLastCalledWith('open the calculator', 'en');
    expect(hook.phase).toBe('working');
  });
});

describe('with an AI key on the phone', () => {
  beforeEach(() => void (mockKey = true));

  it('reads out the first sentence while the rest is still written', async () => {
    let finish: (v: unknown) => void = () => undefined;
    let tell: (t: string) => void = () => undefined;
    mockAsk.mockImplementation((_t, _b, onText) => {
      tell = onText;
      return new Promise((r) => (finish = r));
    });
    await sentence('why is the sky blue');
    await act(async () => tell('Because air scatters blue light. It'));
    expect(mockSpoken).toEqual(['Because air scatters blue light.']);
    const all = 'Because air scatters blue light. It does so more than red.';
    await act(async () => finish({ kind: 'said', text: all }));
    await act(async () => mockSaying!.done());
    expect(mockSpoken[1]!.trim()).toBe('It does so more than red.');
    expect([hook.reply, hook.phase]).toEqual([all, 'speaking']);
    await act(async () => mockSaying!.done());
    expect(hook.phase).toBe('listening');
    expect(mockSubmit).not.toHaveBeenCalled();
  });

  it('gives work to the PC, with what "that" means', async () => {
    mockAsk.mockResolvedValueOnce({ kind: 'said', text: 'Paris.' });
    await sentence('what is the capital of France');
    await act(async () => mockSaying!.done());
    mockAsk.mockResolvedValueOnce({ kind: 'pc', request: 'Write Paris in Notepad' });
    await sentence('write that in notepad');
    expect(mockAsk.mock.calls[1]![1]).toEqual([{ you: 'what is the capital of France', jarvis: 'Paris.' }]);
    expect(mockSubmit).toHaveBeenCalledWith('Write Paris in Notepad', 'en');
  });

  it('does not ask about what is clearly work', async () => {
    await sentence('open notepad');
    expect(mockAsk).not.toHaveBeenCalled();
    expect(mockSubmit).toHaveBeenCalledWith('open notepad', 'en');
  });

  it('asks the PC when the AI does not answer', async () => {
    mockAsk.mockRejectedValue(new Error('no answer'));
    await sentence('why is the sky blue');
    expect(mockSubmit).toHaveBeenCalledWith('why is the sky blue', 'en');
  });
});

const SIMPLE = { names: ['facebook'], before: ['open'], after: ['kholo'], phrases: [] };
const knowsSimple = () => act(async () => store.dispatch({ kind: 'simple_loaded', simple: SIMPLE }));

it('runs a simple command half a second after the last word', async () => {
  await knowsSimple();
  await hearWords('open', 'open facebook');
  await wait(450);
  expect(mockSubmit).not.toHaveBeenCalled();
  await wait(100);
  expect(mockSubmit).toHaveBeenCalledWith('open facebook', 'en');
});

it('waits for the rest when you go on talking', async () => {
  await knowsSimple();
  await hearWords('open facebook');
  await wait(400);
  await hearWords('open facebook and write to sam');
  await wait(1_000);
  expect(mockSubmit).not.toHaveBeenCalled();
  await wait(150);
  expect(mockSubmit).toHaveBeenCalledTimes(1);
  expect(mockSubmit).toHaveBeenCalledWith('open facebook and write to sam', 'en');
});

it('waits as before with an older PC', async () => {
  await hearWords('open facebook');
  await wait(1_000);
  expect(mockSubmit).not.toHaveBeenCalled();
  await wait(150);
  expect(mockSubmit).toHaveBeenCalledTimes(1);
});

it('does not ask the AI of the phone about a simple command', async () => {
  mockKey = true;
  await knowsSimple();
  await hearWords('facebook kholo');
  await wait(600);
  expect(mockAsk).not.toHaveBeenCalled();
  expect(mockSubmit).toHaveBeenCalledTimes(1);
});
