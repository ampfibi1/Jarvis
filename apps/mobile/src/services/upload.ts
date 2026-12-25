import { File } from 'expo-file-system';
import * as FileSystem from 'expo-file-system/legacy';

import type { RawUploader } from './http';

/**
 * Raw-body upload (no multipart): the file bytes are the request body.
 *
 * Reads the file and POSTs it with fetch. The old native background upload
 * failed on real phones ("Could not upload the recording to the PC"); it is
 * kept only as a fallback, in the foreground.
 */
export const nativeUploader: RawUploader = async (url, fileUri, headers) => {
  let firstError: unknown = null;
  let timedOut = false;
  try {
    const data = await new File(fileUri).arrayBuffer();
    const ctrl = new AbortController();
    const timer = setTimeout(() => {
      timedOut = true;
      ctrl.abort();
    }, 60_000);
    try {
      const res = await fetch(url, {
        method: 'POST',
        headers,
        body: new Uint8Array(data),
        signal: ctrl.signal,
      });
      return { status: res.status, body: await res.text() };
    } finally {
      clearTimeout(timer);
    }
  } catch (e) {
    firstError = e;
  }
  // The PC already has the recording: sending it again would only make the user
  // wait twice and use up the Gemini quota.
  if (timedOut) throw new Error('the PC took too long to answer');
  try {
    const r = await FileSystem.uploadAsync(url, fileUri, {
      httpMethod: 'POST',
      uploadType: FileSystem.FileSystemUploadType.BINARY_CONTENT,
      sessionType: FileSystem.FileSystemSessionType.FOREGROUND,
      headers,
    });
    return { status: r.status, body: r.body };
  } catch (e) {
    const why = (x: unknown) => (x instanceof Error ? x.message : String(x));
    throw new Error(`${why(firstError)} / ${why(e)}`);
  }
};

/** The recording's bytes; `type` only where the platform chose another than m4a. */
export async function readRecording(uri: string): Promise<{ data: Uint8Array; type?: string }> {
  return { data: new Uint8Array(await new File(uri).arrayBuffer()) };
}

export async function fileSize(uri: string): Promise<number | null> {
  try {
    const info = await FileSystem.getInfoAsync(uri);
    return info.exists && typeof info.size === 'number' ? info.size : null;
  } catch {
    return null;
  }
}

export async function deleteFile(uri: string): Promise<void> {
  try {
    await FileSystem.deleteAsync(uri, { idempotent: true });
  } catch {
    /* best effort */
  }
}

/** Recordings of an earlier run: from before they were deleted, or it was closed while listening. */
export async function deleteOldRecordings(): Promise<void> {
  for (const folder of ['Audio', 'ExpoAudio']) { // Android, iOS
    const dir = `${FileSystem.cacheDirectory}${folder}/`;
    const names = await FileSystem.readDirectoryAsync(dir).catch(() => []);
    for (const name of names) if (name.startsWith('recording-')) await deleteFile(dir + name);
  }
}
