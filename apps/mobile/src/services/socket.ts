import type { SocketFactory, SocketLike } from './agentClient';

/** React Native's WebSocket takes a third `{headers}` argument (the DOM typing doesn't know it). */
type RNWebSocketCtor = new (
  url: string,
  protocols: string | string[] | null,
  options: { headers: Record<string, string> },
) => SocketLike;

export const openSocket: SocketFactory = (url, headers) =>
  new (WebSocket as unknown as RNWebSocketCtor)(url, null, { headers });
