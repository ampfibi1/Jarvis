import * as Crypto from 'expo-crypto';

/** RFC 4122 v4 UUID from a CSPRNG (Web Crypto when present, else expo-crypto). */
export function uuidv4(): string {
  const c = (globalThis as { crypto?: { randomUUID?: () => string } }).crypto;
  if (c && typeof c.randomUUID === 'function') return c.randomUUID();
  return Crypto.randomUUID();
}
