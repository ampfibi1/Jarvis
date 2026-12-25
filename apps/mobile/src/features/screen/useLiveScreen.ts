import { useFocusEffect } from 'expo-router';
import { useCallback, useEffect, useRef, useState } from 'react';
import { AppState } from 'react-native';

import { AgentRequestError } from '../../services/agentClient';
import { captureScreen, describeError } from '../../services/session';
import { store, useAppState } from '../../state/store';

export const SCREEN_MAX_WIDTH = 1280;
export const REFRESH_MS = 1000;
/** Soonest follow-up capture after input, inside the agent's 4 screenshots/s budget. */
export const KICK_GAP_MS = 300;

/** The PC skipped a capture because it was busy: not worth showing. */
function isTransient(e: unknown) {
  return e instanceof AgentRequestError && (e.code === 'BUSY' || e.code === 'RATE_LIMITED');
}

/**
 * Asks for one picture after the other. The PC answers when something changed, or after a
 * few seconds, so this is quick on a fast connection and never piles up on a slow one.
 * Returns the way to end it.
 */
export function watch(maxWidth: number, tell: (error: string | null) => void): () => void {
  let over = false;
  const next = async () => {
    while (!over) {
      if (AppState.currentState !== 'background') {
        try {
          await captureScreen(maxWidth, 0, store.getState().screenshot?.id ?? 0);
          if (!over) tell(null);
          continue;
        } catch (e) {
          if (!over && !isTransient(e)) tell(describeError(e));
        }
      }
      await new Promise((resolve) => setTimeout(resolve, REFRESH_MS));
    }
  };
  void next();
  return () => {
    over = true;
  };
}

/**
 * Keeps the latest picture of the PC in the store while the screen using it is in front
 * and the PC is online. A PC with a JARVIS before 0.12 is asked once a second instead.
 */
export function useLiveScreen(enabled = true, maxWidth = SCREEN_MAX_WIDTH) {
  const online = useAppState((s) => s.connection === 'online');
  const live = useAppState((s) => s.status?.live_screen === true);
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
      if (live && enabled) return; // it comes by itself
      const wait = Math.max(delayMs, lastStart.current + KICK_GAP_MS - Date.now());
      kickTimer.current = setTimeout(() => {
        kickTimer.current = null;
        if (inFlight.current) again.current = true;
        else void refresh();
      }, wait);
    },
    [refresh, live, enabled],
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
      if (live) return watch(maxWidth, setError);
      void refresh();
      const t = setInterval(() => void refresh(), REFRESH_MS);
      return () => clearInterval(t);
    }, [enabled, online, live, maxWidth, refresh]),
  );

  useEffect(() => {
    if (!online) inFlight.current = false;
  }, [online]);

  return { refresh, kick, error };
}
