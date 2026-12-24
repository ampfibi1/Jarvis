import { usePathname } from 'expo-router';
import { GLView, type ExpoWebGLRenderingContext } from 'expo-gl';
import { useEffect, useRef } from 'react';
import { AppState, PixelRatio } from 'react-native';

import { painter } from './paint';
import type { Stage } from './stage';

export interface SurfaceProps {
  stage: Stage;
  width: number;
  height: number;
  /** One picture, no movement. */
  still: boolean;
  /** It is there on every page. */
  always: boolean;
  /** The graphics chip cannot draw it. */
  onFail: () => void;
}

/** Two pixels a point are enough for water; phones have up to four. */
const SHARE = Math.min(1, 2 / PixelRatio.get());

/** Draws on the phone. Pages below the one in front do not use the battery. */
export function Surface({ stage, width, height, still, always, onFail }: SurfaceProps) {
  const path = usePathname();
  const home = useRef(path).current;
  const live = useRef({ still, shown: true });
  live.current = { still, shown: always || path === home };
  const end = useRef(() => undefined as void);
  useEffect(() => () => end.current(), []);

  const start = (gl: ExpoWebGLRenderingContext) => {
    let paint: ReturnType<typeof painter>;
    try {
      paint = painter(gl);
    } catch {
      onFail();
      return;
    }
    let frame = 0;
    let last = 0;
    let drawn = -1;
    end.current = () => cancelAnimationFrame(frame);
    const tick = (now: number) => {
      frame = requestAnimationFrame(tick);
      const { still: quiet, shown } = live.current;
      if (!shown || AppState.currentState !== 'active') return;
      if (quiet ? drawn === stage.version : now - last < (stage.lively ? 15 : 30)) return;
      if (!quiet) stage.step(Math.min(0.1, (now - last) / 1000));
      last = now;
      drawn = stage.version;
      const wide = gl.drawingBufferWidth;
      paint(stage, wide, gl.drawingBufferHeight, wide / width);
      gl.endFrameEXP();
    };
    frame = requestAnimationFrame(tick);
  };
  return (
    <GLView
      // A new size needs a new drawing area.
      key={`${width}x${height}`}
      pointerEvents="none"
      onContextCreate={start}
      style={{
        position: 'absolute',
        left: (width - width * SHARE) / 2,
        top: (height - height * SHARE) / 2,
        width: width * SHARE,
        height: height * SHARE,
        transform: [{ scale: 1 / SHARE }],
      }}
    />
  );
}
