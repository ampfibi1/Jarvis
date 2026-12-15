import * as FileSystem from 'expo-file-system/legacy';

import type { RawUploader } from './http';

/** Native raw-body upload (no multipart): the file bytes are the request body. */
export const nativeUploader: RawUploader = async (url, fileUri, headers) => {
  const r = await FileSystem.uploadAsync(url, fileUri, {
    httpMethod: 'POST',
    uploadType: FileSystem.FileSystemUploadType.BINARY_CONTENT,
    headers,
  });
  return { status: r.status, body: r.body };
};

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
