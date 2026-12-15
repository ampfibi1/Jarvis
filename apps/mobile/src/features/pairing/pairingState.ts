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

/** A one-off message for the pairing screen (e.g. "this phone was removed on the PC"). */
let notice: string | null = null;

export function setPairingNotice(n: string | null) {
  notice = n;
}

export function takePairingNotice(): string | null {
  const n = notice;
  notice = null;
  return n;
}
