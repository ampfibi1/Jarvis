import type { SocketFactory } from './agentClient';
import { authHeader, type DeviceCredential } from './credentials';
import { withType, type HttpClientOptions, type RawUploader } from './http';
import { linkFetch, linkRequest, linkSocket } from './link/api';
import type { Route } from './link/dial';
import { nativeUploader, readRecording } from './upload';

/**
 * How requests get to the PC of a credential: over the built-in connection, or by
 * https for a PC that is behind somebody's own proxy (also those paired before 0.9).
 */
export function apiOf(c: DeviceCredential): HttpClientOptions {
  return {
    baseUrl: c.baseUrl,
    authorization: authHeader(c),
    ...(c.link ? { fetchImpl: linkFetch(c.link) } : {}),
  };
}

export function socketOf(
  c: DeviceCredential,
  connected: (route: Route, about: Record<string, unknown>) => void,
): { socketFactory?: SocketFactory } {
  return c.link ? { socketFactory: linkSocket(c.link, connected) } : {};
}

const UPLOAD_MS = 60_000;

export function uploaderOf(c: DeviceCredential): RawUploader {
  const link = c.link;
  if (!link) return nativeUploader;
  return async (url, uri, headers) => {
    const { data, type } = await readRecording(uri);
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), UPLOAD_MS);
    try {
      const r = await linkRequest(link, url, {
        method: 'POST',
        headers: type ? withType(headers, type) : headers,
        body: data,
        signal: ctrl.signal,
      });
      return { status: r.status, body: new TextDecoder().decode(r.body) };
    } catch (e) {
      if (ctrl.signal.aborted) throw new Error('the PC took too long to answer');
      throw e;
    } finally {
      clearTimeout(timer);
    }
  };
}
