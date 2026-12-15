import { useFocusEffect } from 'expo-router';
import { useCallback, useEffect, useRef, useState } from 'react';

import { captureScreen, describeError } from '../../services/session';
import { useAppState } from '../../state/store';

export const SCREEN_MAX_WIDTH = 1280;
export const REFRESH_MS = 1000;

/**
 * Keeps the latest PC screenshot in the store while the screen using it is
 * focused and the PC is online (pull model, never more than one in flight).
 */
export function useLiveScreen(enabled = true, maxWidth = SCREEN_MAX_WIDTH) {
  const online = useAppState((s) => s.connection === 'online');
  const [error, setError] = useState<string | null>(null);
  const inFlight = useRef(false);

  const refresh = useCallback(async () => {
    if (inFlight.current) return;
    inFlight.current = true;
    try {
      await captureScreen(maxWidth);
      setError(null);
    } catch (e) {
      setError(describeError(e));
    } finally {
      inFlight.current = false;
    }
  }, [maxWidth]);

  useFocusEffect(
    useCallback(() => {
      if (!enabled || !online) return undefined;
      void refresh();
      const t = setInterval(() => void refresh(), REFRESH_MS);
      return () => clearInterval(t);
    }, [enabled, online, refresh]),
  );

  useEffect(() => {
    if (!online) inFlight.current = false;
  }, [online]);

  return { refresh, error };
}
