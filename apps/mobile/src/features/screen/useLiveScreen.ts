import { useFocusEffect } from 'expo-router';
import { useCallback, useEffect, useRef, useState } from 'react';

import { AgentRequestError } from '../../services/agentClient';
import { captureScreen, describeError } from '../../services/session';
import { useAppState } from '../../state/store';

export const SCREEN_MAX_WIDTH = 1280;
export const REFRESH_MS = 1000;
/** Soonest follow-up capture after input, inside the agent's 4 screenshots/s budget. */
export const KICK_GAP_MS = 300;

/** The PC skipped a capture because it was busy: not worth showing. */
function isTransient(e: unknown) {
  return e instanceof AgentRequestError && (e.code === 'BUSY' || e.code === 'RATE_LIMITED');
}

/**
 * Keeps the latest PC screenshot in the store while the screen using it is
 * focused and the PC is online (pull model, never more than one in flight).
 */
export function useLiveScreen(enabled = true, maxWidth = SCREEN_MAX_WIDTH) {
  const online = useAppState((s) => s.connection === 'online');
  const [error, setError] = useState<string | null>(null);
  const inFlight = useRef(false);
  const lastStart = useRef(0);
  const kickTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  /** Something changed on the PC while a picture was under way: another one follows it. */
  const again = useRef(false);
  const kickRef = useRef<(delayMs?: number) => void>(() => undefined);
  const gone = useRef(false);

  const refresh = useCallback(async () => {
    if (inFlight.current) return;
    inFlight.current = true;
    lastStart.current = Date.now();
    try {
      await captureScreen(maxWidth);
      setError(null);
    } catch (e) {
      if (!isTransient(e)) setError(describeError(e));
    } finally {
      inFlight.current = false;
      if (again.current) {
        again.current = false;
        kickRef.current(0);
      }
    }
  }, [maxWidth]);

  /**
   * Ask for a fresh picture soon, e.g. right after a click or while scrolling,
   * so the result shows up without waiting for the next periodic refresh.
   */
  const kick = useCallback(
    (delayMs = 150) => {
      if (kickTimer.current || gone.current) return;
      const wait = Math.max(delayMs, lastStart.current + KICK_GAP_MS - Date.now());
      kickTimer.current = setTimeout(() => {
        kickTimer.current = null;
        if (inFlight.current) again.current = true;
        else void refresh();
      }, wait);
    },
    [refresh],
  );
  kickRef.current = kick;

  useEffect(() => {
    gone.current = false;
    return () => {
      gone.current = true;
      if (kickTimer.current) clearTimeout(kickTimer.current);
      kickTimer.current = null;
    };
  }, []);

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

  return { refresh, kick, error };
}
