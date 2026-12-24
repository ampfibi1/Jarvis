import type { SocketFactory, SocketLike } from './agentClient';

export const PROTOCOL = 'jarvis.v1';
export const AUTH_PREFIX = 'jarvis.auth.';

/**
 * A browser cannot add an Authorization header to a WebSocket. The credential
 * goes into the list of sub-protocols instead: also a header, so unlike a URL
 * it does not end up in logs or in the browser's history.
 */
export const openSocket: SocketFactory = (url, headers) => {
  const credential = (headers.Authorization ?? '').replace(/^Bearer /, '');
  return new WebSocket(url, [PROTOCOL, AUTH_PREFIX + credential]) as unknown as SocketLike;
};
