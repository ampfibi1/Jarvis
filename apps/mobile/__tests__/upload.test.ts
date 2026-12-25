import * as FileSystem from 'expo-file-system/legacy';

import { deleteOldRecordings, nativeUploader } from '../src/services/upload';

jest.mock('expo-file-system', () => ({
  File: class {
    arrayBuffer() {
      return Promise.resolve(new ArrayBuffer(4));
    }
  },
}));
jest.mock('expo-file-system/legacy', () => ({
  uploadAsync: jest.fn(() => Promise.resolve({ status: 200, body: '{}' })),
  cacheDirectory: 'file:///cache/',
  readDirectoryAsync: (dir: string) => mockRead(dir),
  deleteAsync: jest.fn(() => Promise.resolve()),
  FileSystemUploadType: { BINARY_CONTENT: 0 },
  FileSystemSessionType: { FOREGROUND: 1 },
}));

const mockRead = jest.fn((_dir: string): Promise<string[]> => Promise.resolve([]));
const realFetch = globalThis.fetch;
afterEach(() => {
  globalThis.fetch = realFetch;
  jest.useRealTimers();
  jest.clearAllMocks();
});

it('does not send the recording twice when the PC is slow', async () => {
  jest.useFakeTimers();
  globalThis.fetch = ((_u: string, init: RequestInit) =>
    new Promise((_res, rej) => {
      init.signal?.addEventListener('abort', () => rej(new Error('Aborted')));
    })) as typeof fetch;
  const p = expect(nativeUploader('https://pc/x', 'file:///a.m4a', {})).rejects.toThrow('took too long');
  await jest.advanceTimersByTimeAsync(61_000);
  await p;
  expect(FileSystem.uploadAsync).not.toHaveBeenCalled();
});

it('falls back to the native upload when fetch itself fails', async () => {
  globalThis.fetch = (() => Promise.reject(new Error('Network request failed'))) as typeof fetch;
  await expect(nativeUploader('https://pc/x', 'file:///a.m4a', {})).resolves.toEqual({ status: 200, body: '{}' });
});

it.each(['Audio', 'ExpoAudio'])('deletes the recordings an earlier run left in %s, and nothing else', async (folder) => {
  mockRead.mockImplementation((dir) =>
    dir === `file:///cache/${folder}/`
      ? Promise.resolve(['recording-1.m4a', 'song.mp3', 'recording-2.m4a'])
      : Promise.reject(new Error('no such folder')),
  );
  await deleteOldRecordings();
  expect((FileSystem.deleteAsync as jest.Mock).mock.calls.map((c: unknown[]) => c[0])).toEqual([
    `file:///cache/${folder}/recording-1.m4a`,
    `file:///cache/${folder}/recording-2.m4a`,
  ]);
});
