import { useSyncExternalStore } from 'react';

import * as storage from '../../services/secureStorage';

/** How JARVIS listens on this device. */
export interface TalkSettings {
  /** The phone writes the words down while they are spoken; otherwise the PC does it afterwards. */
  live: boolean;
  /** Talking over JARVIS interrupts it. */
  interrupt: boolean;
}

const KEY = 'jarvis.talk';
let now: TalkSettings = { live: true, interrupt: true };
const listeners = new Set<() => void>();

export const talkSettings = (): TalkSettings => now;

function use(next: TalkSettings): void {
  now = next;
  for (const f of listeners) f();
}

export async function loadTalkSettings(): Promise<void> {
  try {
    const kept = JSON.parse((await storage.getItem(KEY)) ?? '{}') as Partial<TalkSettings>;
    use({ live: kept.live !== false, interrupt: kept.interrupt !== false });
  } catch {
    /* as it was */
  }
}

export async function changeTalkSettings(change: Partial<TalkSettings>): Promise<void> {
  use({ ...now, ...change });
  await storage.setItem(KEY, JSON.stringify(now));
}

export function useTalkSettings(): TalkSettings {
  return useSyncExternalStore(
    (f) => {
      listeners.add(f);
      return () => listeners.delete(f);
    },
    talkSettings,
    talkSettings,
  );
}
