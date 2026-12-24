import * as FileSystem from 'expo-file-system/legacy';

import { nativeUploader } from '../src/services/upload';

jest.mock('expo-file-system', () => ({
  File: class {
    arrayBuffer() {
      return Promise.resolve(new ArrayBuffer(4));
    }
  },
}));
jest.mock('expo-file-system/legacy', () => ({
  uploadAsync: jest.fn(() => Promise.resolve({ status: 200, body: '{}' })),
  FileSystemUploadType: { BINARY_CONTENT: 0 },
  FileSystemSessionType: { FOREGROUND: 1 },
}));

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
