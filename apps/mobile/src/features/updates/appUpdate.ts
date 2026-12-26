import * as Updates from 'expo-updates';
import { useEffect, useSyncExternalStore } from 'react';
import { AppState } from 'react-native';

import { isTerminal } from '../../state/reducer';
import { store } from '../../state/store';
import { AWAY_MS, bigUpdate, LATEST, LOOK_MS, type BigUpdate } from './newer';

let big: BigUpdate | null = null;
const listeners = new Set<() => void>();
const listen = (f: () => void) => {
  listeners.add(f);
  return () => void listeners.delete(f);
};

async function look(): Promise<void> {
  const answer = await fetch(LATEST, { headers: { Accept: 'application/json' } });
  big = answer.ok ? bigUpdate(await answer.json(), Updates.runtimeVersion) : big;
  for (const f of listeners) f();
  // Android looked at the start already; phones keep an app open for days.
  if ((await Updates.checkForUpdateAsync()).isAvailable) await Updates.fetchUpdateAsync();
}

/** Once, in the root of the app. */
export function useAppUpdates(): void {
  const { isUpdatePending } = Updates.useUpdates();
  useEffect(() => {
    if (!Updates.isEnabled) return;
    let looked = Date.now();
    let left = 0;
    // Offline, or the server is not there: the next time will do.
    void look().catch(() => undefined);
    const sub = AppState.addEventListener('change', (s) => {
      if (s === 'background') left = Date.now();
      if (s !== 'active') return;
      const task = store.getState().status?.active_task;
      const away = left > 0 && Date.now() - left > AWAY_MS;
      if (isUpdatePending && away && (!task || isTerminal(task))) {
        startNow();
      } else if (Date.now() - looked > LOOK_MS) {
        looked = Date.now();
        void look().catch(() => undefined);
      }
    });
    return () => sub.remove();
  }, [isUpdatePending]);
}

/** A version that has to be installed; null: there is none. */
export function useBigUpdate(): BigUpdate | null {
  return useSyncExternalStore(listen, () => big);
}

/** A small one is here and starts with the app the next time. */
export function useSmallUpdate(): boolean {
  return Updates.useUpdates().isUpdatePending;
}

export function startNow(): void {
  void Updates.reloadAsync().catch(() => undefined);
}
