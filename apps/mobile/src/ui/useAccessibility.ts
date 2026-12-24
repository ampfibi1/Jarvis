import { useEffect, useState } from 'react';
import { AccessibilityInfo, Platform } from 'react-native';

/** The system's "reduce motion" switch, followed live. */
export function useReducedMotion(): boolean {
  const [on, setOn] = useState(false);
  useEffect(() => {
    let live = true;
    void AccessibilityInfo.isReduceMotionEnabled()
      .then((v) => live && setOn(Boolean(v)))
      .catch(() => undefined);
    const sub = AccessibilityInfo.addEventListener('reduceMotionChanged', setOn);
    return () => {
      live = false;
      sub?.remove();
    };
  }, []);
  return on;
}

/** "Reduce transparency" on iPhones and in browsers; Android has no such switch. */
export function useReducedTransparency(): boolean {
  const [on, setOn] = useState(false);
  useEffect(() => {
    if (Platform.OS === 'web') {
      setOn(window.matchMedia?.('(prefers-reduced-transparency: reduce)').matches ?? false);
      return;
    }
    if (Platform.OS !== 'ios') return;
    let live = true;
    void AccessibilityInfo.isReduceTransparencyEnabled()
      .then((v) => live && setOn(Boolean(v)))
      .catch(() => undefined);
    const sub = AccessibilityInfo.addEventListener('reduceTransparencyChanged', setOn);
    return () => {
      live = false;
      sub?.remove();
    };
  }, []);
  return on;
}
