import { useSyncExternalStore } from 'react';

/** Whether a credential is loaded. 'unknown' until SecureStore has been read. */
export type PairingStatus = 'unknown' | 'paired' | 'unpaired';

let status: PairingStatus = 'unknown';
const listeners = new Set<() => void>();

export function setPairingStatus(s: PairingStatus) {
  if (s === status) return;
  status = s;
  for (const l of [...listeners]) l();
}

export function usePairingStatus(): PairingStatus {
  return useSyncExternalStore(
    (fn) => {
      listeners.add(fn);
      return () => {
        listeners.delete(fn);
      };
    },
    () => status,
    () => status,
  );
}
