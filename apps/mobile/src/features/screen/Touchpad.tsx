import { useEffect, useMemo, useRef, type ReactNode } from 'react';
import {
  PanResponder,
  Platform,
  View,
  type GestureResponderEvent,
  type LayoutChangeEvent,
  type PanResponderGestureState,
  type StyleProp,
  type ViewStyle,
} from 'react-native';

/** A touch shorter than this that barely moved is a tap. */
export const TAP_MS = 250;
export const TAP_SLOP = 8;

/** Browsers would otherwise scroll the page or select text while a finger drags. */
const NO_BROWSER_GESTURES = (
  Platform.OS === 'web' ? { touchAction: 'none', userSelect: 'none' } : {}
) as ViewStyle;

export interface TouchpadHandlers {
  /** One finger moved by (dx, dy) dp since the last call. */
  onMove: (dx: number, dy: number, padWidth: number) => void;
  /** Two fingers moved by (dx, dy) dp since the last call. */
  onScroll: (dx: number, dy: number) => void;
  /** Quick tap with this many fingers (1 = left click, 2 = right click). */
  onTap: (fingers: number) => void;
}

interface Gesture {
  start: number;
  maxFingers: number;
  fingers: number;
  lastX: number;
  lastY: number;
  travel: number;
}

/**
 * A laptop-style touchpad: drag one finger to move the PC's cursor, tap to
 * click, tap with two fingers to right-click, drag two fingers to scroll.
 */
export function Touchpad({
  onMove,
  onScroll,
  onTap,
  style,
  children,
  disabled,
  onActive,
}: TouchpadHandlers & {
  style?: StyleProp<ViewStyle>;
  children?: ReactNode;
  disabled?: boolean;
  /** Called with true when a finger lands and false when the gesture ends. */
  onActive?: (active: boolean) => void;
}) {
  const width = useRef(1);
  const g = useRef<Gesture | null>(null);
  // Latest handlers without re-creating the responder on every render.
  const h = useRef<TouchpadHandlers>({ onMove, onScroll, onTap });
  h.current = { onMove, onScroll, onTap };
  const off = useRef(disabled);
  off.current = disabled;
  const active = useRef(onActive);
  active.current = onActive;

  const responder = useMemo(() => {
    const begin = (e: GestureResponderEvent, s: PanResponderGestureState) => {
      const fingers = Math.max(1, e.nativeEvent.touches.length);
      g.current = {
        start: Date.now(),
        maxFingers: fingers,
        fingers,
        lastX: s.dx,
        lastY: s.dy,
        travel: 0,
      };
      active.current?.(true);
    };
    return PanResponder.create({
      onStartShouldSetPanResponder: () => !off.current,
      onMoveShouldSetPanResponder: () => !off.current,
      // Keep the gesture even when a parent ScrollView wants it.
      onPanResponderTerminationRequest: () => false,
      onShouldBlockNativeResponder: () => true,
      onPanResponderGrant: begin,
      onPanResponderMove: (e, s) => {
        const cur = g.current;
        if (!cur) return;
        const fingers = Math.max(1, e.nativeEvent.touches.length);
        if (fingers !== cur.fingers) {
          // The centroid jumps when a finger lands or lifts: re-baseline.
          cur.fingers = fingers;
          cur.maxFingers = Math.max(cur.maxFingers, fingers);
          cur.lastX = s.dx;
          cur.lastY = s.dy;
          return;
        }
        const dx = s.dx - cur.lastX;
        const dy = s.dy - cur.lastY;
        cur.lastX = s.dx;
        cur.lastY = s.dy;
        cur.travel += Math.hypot(dx, dy);
        if (dx === 0 && dy === 0) return;
        if (fingers >= 2) h.current.onScroll(dx, dy);
        else if (cur.maxFingers === 1) h.current.onMove(dx, dy, width.current);
      },
      onPanResponderRelease: () => {
        const cur = g.current;
        g.current = null;
        active.current?.(false);
        if (!cur) return;
        if (Date.now() - cur.start <= TAP_MS && cur.travel <= TAP_SLOP) {
          h.current.onTap(cur.maxFingers);
        }
      },
      onPanResponderTerminate: () => {
        g.current = null;
        active.current?.(false);
      },
    });
  }, []);

  // Taken away under a finger (somebody else took control): the gesture ends here.
  useEffect(
    () => () => {
      if (g.current) active.current?.(false);
    },
    [],
  );

  const onLayout = (e: LayoutChangeEvent) => {
    width.current = Math.max(1, e.nativeEvent.layout.width);
  };

  return (
    <View onLayout={onLayout} style={[NO_BROWSER_GESTURES, style]} {...responder.panHandlers}>
      {children}
    </View>
  );
}
