/**
 * New versions of the Android app. A small one (screens, words, pictures, letters, logic)
 * comes by itself: expo-updates fetches it and checks its signature. One that needs new
 * parts of Android has a higher `runtime`; for that the app shows an Update button.
 */
export const SITE = 'https://jarvis-relay.abdullahtamjid189.workers.dev';
/** Written by relay/app.mjs. */
export const LATEST = `${SITE}/app/android/latest.json`;
/** The only place a big version may come from, whatever the answer says. */
const DOWNLOADS = 'https://github.com/ampfibi1/Jarvis/releases/';

export const AWAY_MS = 5 * 60_000; // so long out of sight, and nobody minds a fresh start
export const LOOK_MS = 3 * 3600_000;

export interface BigUpdate {
  version: string;
  url: string;
}

/** What the server says about the newest version, for an app with these Android parts. */
export function bigUpdate(answer: unknown, runtime: string | null): BigUpdate | null {
  if (typeof answer !== 'object' || answer === null) return null;
  const { version, url, runtime: there } = answer as Record<string, unknown>;
  if (typeof version !== 'string' || !/^\d+\.\d+\.\d+$/.test(version)) return null;
  if (typeof url !== 'string' || !url.startsWith(DOWNLOADS)) return null;
  if (typeof there !== 'string' || !/^\d+$/.test(there) || !/^\d+$/.test(runtime ?? '')) return null;
  return Number(there) > Number(runtime) ? { version, url } : null;
}
