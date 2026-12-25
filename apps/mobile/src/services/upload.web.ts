import type { RawUploader } from './http';

/** The recording is a blob: address in a browser. Its type depends on the browser. */
export const nativeUploader: RawUploader = async (url, fileUri, headers) => {
  const blob = await (await fetch(fileUri)).blob();
  const type = blob.type.split(';')[0]?.trim().toLowerCase();
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), 60_000);
  try {
    const res = await fetch(url, {
      method: 'POST',
      headers: { ...headers, 'Content-Type': type || 'audio/webm' },
      body: blob,
      signal: ctrl.signal,
    });
    return { status: res.status, body: await res.text() };
  } catch (e) {
    if (ctrl.signal.aborted) throw new Error('the PC took too long to answer');
    throw e;
  } finally {
    clearTimeout(timer);
  }
};

export async function readRecording(uri: string): Promise<{ data: Uint8Array; type?: string }> {
  const blob = await (await fetch(uri)).blob();
  const type = blob.type.split(';')[0]?.trim().toLowerCase() || 'audio/webm';
  return { data: new Uint8Array(await blob.arrayBuffer()), type };
}

export async function fileSize(uri: string): Promise<number | null> {
  try {
    return (await (await fetch(uri)).blob()).size;
  } catch {
    return null;
  }
}

export async function deleteFile(uri: string): Promise<void> {
  URL.revokeObjectURL(uri);
}

/** A browser forgets them with the page. */
export async function deleteOldRecordings(): Promise<void> {}
