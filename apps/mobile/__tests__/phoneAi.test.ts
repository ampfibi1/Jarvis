const mockFetch = jest.fn();
jest.mock('expo/fetch', () => ({ fetch: (...a: unknown[]) => mockFetch(...a) }));
const mockStored = new Map<string, string>();
jest.mock('../src/services/secureStorage', () => ({
  getItem: async (k: string) => mockStored.get(k) ?? null,
  setItem: async (k: string, v: string) => void mockStored.set(k, v),
  deleteItem: async (k: string) => void mockStored.delete(k),
}));

import { askPhoneAi, isWork, phoneService, removePhoneKey, savePhoneKey } from '../src/features/ai/phoneAi';

const GEMINI = 'AIza' + 'x'.repeat(35);
const answer = (status: number, ...chunks: string[]) => ({
  ok: status === 200,
  status,
  body: new ReadableStream<Uint8Array>({
    start(c) {
      for (const x of chunks) c.enqueue(new TextEncoder().encode(x));
      c.close();
    },
  }),
});
const gemini = (text: string) => `data: ${JSON.stringify({ candidates: [{ content: { parts: [{ text }] } }] })}\r\n\r\n`;
const ask = async (text = 'why?') => {
  const seen: string[] = [];
  const result = await askPhoneAi(text, [{ you: 'a', jarvis: 'b' }], (x) => seen.push(x), new AbortController().signal);
  return { result, seen };
};

beforeEach(async () => {
  mockFetch.mockReset();
  mockStored.clear();
  await removePhoneKey();
});
const withKey = async (key = GEMINI) => {
  mockFetch.mockResolvedValueOnce(answer(200));
  await savePhoneKey(` ${key} \n`);
  mockFetch.mockReset();
};

it('keeps only a key that the service accepts', async () => {
  await expect(savePhoneKey('hello')).rejects.toThrow('not a Gemini or OpenRouter key');
  expect(mockFetch).not.toHaveBeenCalled();
  mockFetch.mockResolvedValueOnce(answer(400));
  await expect(savePhoneKey(GEMINI)).rejects.toThrow('does not accept');
  expect([phoneService(), mockStored.size]).toEqual([null, 0]);
  await withKey();
  expect([phoneService(), mockStored.size]).toEqual(['gemini', 1]);
  await removePhoneKey();
  expect([phoneService(), mockStored.size]).toEqual([null, 0]);
});

it('never puts the key into an address', async () => {
  await withKey();
  mockFetch.mockResolvedValueOnce(answer(200, gemini('Hi.')));
  await ask();
  const [url, options] = mockFetch.mock.calls[0]!;
  expect(url).not.toContain(GEMINI);
  expect(options.headers['x-goog-api-key']).toBe(GEMINI);
  expect(options.body).not.toContain(GEMINI);
});

it('gives the answer piece by piece, also when a piece is cut in the middle', async () => {
  await withKey();
  const all = gemini('Blue light ') + gemini('scatters.');
  mockFetch.mockResolvedValueOnce(answer(200, all.slice(0, 20), all.slice(20, 95), all.slice(95)));
  const { result, seen } = await ask();
  expect(seen).toEqual(['Blue light ', 'Blue light scatters.']);
  expect(result).toEqual({ kind: 'said', text: 'Blue light scatters.' });
});

it('never shows a request for the PC as an answer', async () => {
  await withKey();
  mockFetch.mockResolvedValueOnce(answer(200, gemini('<P'), gemini('C>Open'), gemini(' Notepad')));
  const { result, seen } = await ask();
  expect(seen).toEqual([]);
  expect(result).toEqual({ kind: 'pc', request: 'Open Notepad' });
});

it('asks the next model when one is full, but not with a refused key', async () => {
  await withKey();
  mockFetch.mockResolvedValueOnce(answer(429)).mockResolvedValueOnce(answer(200, gemini('Yes.')));
  expect((await ask()).result).toEqual({ kind: 'said', text: 'Yes.' });
  mockFetch.mockReset();
  mockFetch.mockResolvedValue(answer(403));
  await expect(ask()).rejects.toThrow('no answer');
  expect(mockFetch).toHaveBeenCalledTimes(1);
});

it('understands OpenRouter', async () => {
  await withKey('sk-or-v1-abc');
  const piece = (content: string) => `data: ${JSON.stringify({ choices: [{ delta: { content } }] })}\n\n`;
  mockFetch.mockResolvedValueOnce(answer(200, ': OPENROUTER PROCESSING\n\n', piece('Hel'), piece('lo'), 'data: [DONE]\n\n'));
  expect((await ask()).result).toEqual({ kind: 'said', text: 'Hello' });
  expect(mockFetch.mock.calls[0]![1].headers.Authorization).toBe('Bearer sk-or-v1-abc');
});

it('knows clear work for the PC', () => {
  for (const x of ['open Chrome', 'Please close it', 'can you play some music']) expect(isWork(x)).toBe(true);
  for (const x of ['why is the sky blue', 'opening hours of what?', 'tell me a joke']) expect(isWork(x)).toBe(false);
});
