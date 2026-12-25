import { useState } from 'react';

import { canKeepCredential, saveCredential } from '../../services/credentials';
import { HttpError, pair } from '../../services/http';
import { linkFetch } from '../../services/link/api';
import { startSession } from '../../services/session';
import type { PairTarget } from './pairLink';
import { setPairingStatus } from './pairingState';
import { later, said, t } from '../../i18n/language';

export function explain(e: unknown): string {
  if (e instanceof HttpError && (e.status === 401 || e.code === 'PAIRING_FAILED')) {
    return t('The code was used already or is too old. Press "New code" on the PC and scan again.');
  }
  if (e instanceof HttpError && e.status === 429) {
    return t('Too many attempts. Wait a minute, then make a new code on the PC.');
  }
  if (e instanceof HttpError && e.status !== 0) return said(e.message);
  return t(
    "Can't reach your PC. Check that JARVIS is open there and that this device is online, or on the same Wi-Fi.",
  );
}

export const CANNOT_KEEP = later(
  'This device cannot keep the key for your PC, so nothing was paired. In a browser, allow site data (cookies) for this page or leave private browsing, then try again.',
);

/** Exchange the one-time code for this device's own key, and start. */
export function usePair(onPaired: () => void) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const run = async (target: PairTarget, name: string, fallbackName: string) => {
    setError(null);
    setBusy(true);
    const { baseUrl, link } = target;
    const deviceName = name.trim().slice(0, 40) || fallbackName;
    try {
      // First, because the code works only once.
      if (!(await canKeepCredential())) {
        setError(t(CANNOT_KEEP));
        return;
      }
      const r = await pair(baseUrl, target.code, deviceName, link && linkFetch(link));
      const cred = {
        baseUrl,
        ...(link ? { link } : {}),
        deviceId: r.device_id,
        secret: r.device_secret,
        agentName: r.agent_name,
        deviceName,
      };
      await saveCredential(cred);
      startSession(cred);
      setPairingStatus('paired');
      onPaired();
    } catch (e) {
      setError(explain(e));
    } finally {
      setBusy(false);
    }
  };
  return { busy, error, setError, run };
}
