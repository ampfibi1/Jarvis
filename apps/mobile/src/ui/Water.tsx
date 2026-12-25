import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Platform, View, type Animated } from 'react-native';
import Svg, { Circle, Defs, RadialGradient, Stop } from 'react-native-svg';

import { useReducedMotion } from './useAccessibility';
import { Ball, type Rgb, type WaterLook } from './water/ball';
import { Surface } from './water/Surface';

/** Animations run on the UI thread, so a busy app never makes them stutter. */
export const NATIVE = Platform.OS !== 'web';

const rgb = (r: number, g: number, b: number): Rgb => [r / 255, g / 255, b / 255];
/** The colours of the water ball on the PC (island.py). */
export const WATER = {
  blue: { lit: rgb(143, 208, 238), deep: rgb(11, 63, 115) },
  green: { lit: rgb(143, 240, 192), deep: rgb(10, 90, 60) },
  amber: { lit: rgb(255, 213, 138), deep: rgb(122, 67, 0) },
} as const;

/** Room around the ball, which is never quite round. */
const SPILL = 14;

/**
 * A ball of water, the same as on the PC. It vibrates with the voice and when it is touched.
 * One still picture when motion is reduced.
 */
export function Water({
  size,
  colour,
  pace = 0.7,
  busy = 0,
  level,
  touches = 0,
}: {
  size: number;
  colour: keyof typeof WATER;
  /** How fast it flows. */
  pace?: number;
  /** 0 calm .. 1 slow waves run around it. */
  busy?: number;
  /** The voice, 0..1. */
  level?: Animated.Value;
  /** Count it up and the water trembles. */
  touches?: number;
}) {
  const still = useReducedMotion();
  const [plain, setPlain] = useState(false);
  const onFail = useCallback(() => setPlain(true), []);
  const look = useMemo<WaterLook>(() => ({ ...WATER[colour], pace, busy, dense: 0.75 }), [colour, pace, busy]);
  const side = size + 2 * SPILL;
  const made = useRef<Ball | null>(null);
  made.current ??= new Ball(look, side / 2, side / 2, size / 2);
  const ball = made.current;

  useEffect(() => ball.setLook(look, still), [ball, look, still]);
  useEffect(() => ball.place(side / 2, side / 2, size / 2), [ball, side, size]);
  useEffect(() => {
    if (touches > 0 && !still) ball.touch();
  }, [ball, touches, still]);
  useEffect(() => {
    if (!level || still) return;
    const id = level.addListener(({ value }) => {
      ball.level = value;
    });
    return () => {
      level.removeListener(id);
      ball.level = 0;
    };
  }, [ball, level, still]);

  return (
    <View pointerEvents="none" style={{ position: 'absolute', left: -SPILL, top: -SPILL, width: side, height: side }}>
      {plain ? (
        <Plain look={look} side={side} radius={size / 2} />
      ) : (
        <Surface ball={ball} width={side} height={side} still={still} onFail={onFail} />
      )}
    </View>
  );
}

const css = (c: Rgb) => `rgb(${c.map((v) => Math.round(v * 255)).join(', ')})`;

/** A plain ball, for devices that cannot draw the real one. */
function Plain({ look, side, radius }: { look: WaterLook; side: number; radius: number }) {
  return (
    <Svg width={side} height={side}>
      <Defs>
        <RadialGradient id="ball" cx="0.4" cy="0.35" r="0.7">
          <Stop offset="0" stopColor={css(look.lit)} stopOpacity={0.55} />
          <Stop offset="1" stopColor={css(look.deep)} stopOpacity={0.4} />
        </RadialGradient>
      </Defs>
      <Circle cx={side / 2} cy={side / 2} r={radius} fill={css(look.deep)} />
      <Circle cx={side / 2} cy={side / 2} r={radius} fill="url(#ball)" stroke={css(look.lit)} strokeWidth={1} />
    </Svg>
  );
}
