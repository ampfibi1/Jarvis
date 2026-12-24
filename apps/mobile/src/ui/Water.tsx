import { useCallback, useEffect, useId, useMemo, useRef, useState } from 'react';
import { Platform, View, type Animated } from 'react-native';
import Svg, { Defs, LinearGradient, Path, Stop } from 'react-native-svg';

import { useReducedMotion } from './useAccessibility';
import { listenForShaking } from './water/shake';
import type { Body, Rgb, WaterLook } from './water/sim';
import { Stage } from './water/stage';
import { Surface } from './water/Surface';
import { waterPath } from './wave';

/** Animations run on the UI thread, so a busy app never makes them stutter. */
export const NATIVE = Platform.OS !== 'web';

const rgb = (r: number, g: number, b: number): Rgb => [r / 255, g / 255, b / 255];
/** The colours of the water bar on the PC (island.py). */
export const WATER = {
  blue: { lit: rgb(143, 208, 238), deep: rgb(11, 63, 115) },
  green: { lit: rgb(143, 240, 192), deep: rgb(10, 90, 60) },
  amber: { lit: rgb(255, 213, 138), deep: rgb(122, 67, 0) },
  red: { lit: rgb(255, 138, 146), deep: rgb(176, 12, 34) },
} as const;

/** Keeps words readable where a bright streak passes behind them. */
export const ON_WATER = {
  textShadowColor: 'rgba(30, 0, 6, 0.75)',
  textShadowOffset: { width: 0, height: 1 },
  textShadowRadius: 4,
} as const;

/**
 * Water in place of a button's background. It has no fixed shape: it flows, sloshes when the
 * phone or the window is shaken, parts under the mouse, and splashes over the edge of its
 * parent, so the parent must not clip it. One still picture when motion is reduced.
 */
export function Water({
  colour,
  pace = 0.7,
  wild = 0.1,
  dense = 0.9,
  spill = 18,
  level,
  hits = 0,
  always = false,
}: {
  colour: keyof typeof WATER;
  /** How fast it flows. */
  pace?: number;
  /** 0 still .. 1 splashing. */
  wild?: number;
  /** 0 clear .. 1 dark enough to read words on. */
  dense?: number;
  /** Room around the parent for splashes and drops. */
  spill?: number;
  /** The voice, 0..1; lifts the water and makes it splash. */
  level?: Animated.Value;
  /** Count it up and something falls in. */
  hits?: number;
  /** It is there on every page, as in the sidebar. */
  always?: boolean;
}) {
  const still = useReducedMotion();
  const [size, setSize] = useState({ w: 0, h: 0 });
  const [plain, setPlain] = useState(false);
  const onFail = useCallback(() => setPlain(true), []);

  const look = useMemo<WaterLook>(() => ({ ...WATER[colour], pace, wild, dense }), [colour, pace, wild, dense]);
  const width = size.w + 2 * spill;
  const height = size.h + 2.5 * spill; // more room below, for falling drops
  const body = useMemo<Body>(
    // A little smaller than the parent: swells and folds reach over the edge.
    () => [width / 2, spill + size.h / 2, (size.w / 2) * 0.98, (size.h / 2) * 0.9],
    [width, size.w, size.h, spill],
  );
  const stage = useRef<Stage | null>(null);
  stage.current ??= new Stage(look, body);
  const water = stage.current;

  useEffect(() => water.setLook(look, still), [water, look, still]);
  useEffect(() => water.setBody(body), [water, body]);
  useEffect(() => {
    if (hits > 0 && !still) water.hit(0.5, 1);
  }, [water, hits, still]);
  useEffect(() => {
    if (!level || still) return;
    const id = level.addListener(({ value }) => {
      water.level = value;
    });
    return () => {
      level.removeListener(id);
      water.level = 0;
    };
  }, [water, level, still]);
  useEffect(() => (still || plain ? undefined : listenForShaking()), [still, plain]);

  return (
    <View
      pointerEvents="none"
      style={{ position: 'absolute', left: 0, right: 0, top: 0, bottom: 0 }}
      onLayout={(e) => setSize({ w: e.nativeEvent.layout.width, h: e.nativeEvent.layout.height })}
    >
      {size.w > 0 ? (
        <View style={{ position: 'absolute', left: -spill, top: -spill, width, height }}>
          {plain ? (
            <Plain body={body} look={look} width={width} height={height} />
          ) : (
            <Surface stage={water} width={width} height={height} still={still} always={always} onFail={onFail} />
          )}
        </View>
      ) : null}
    </View>
  );
}

const css = (c: Rgb) => `rgb(${c.map((v) => Math.round(v * 255)).join(', ')})`;

/** The same shape in flat colours, for devices that cannot draw the real one. */
function Plain({ body, look, width, height }: { body: Body; look: WaterLook; width: number; height: number }) {
  // Gradient names are shared by the whole page in browsers, so each needs its own.
  const id = `w${useId().replace(/[^A-Za-z0-9]/g, '')}`;
  return (
    <Svg width={width} height={height}>
      <Defs>
        <LinearGradient id={id} x1="0" y1="0" x2="0" y2="1">
          <Stop offset="0" stopColor={css(look.lit)} />
          <Stop offset="0.35" stopColor={css(look.deep)} />
          <Stop offset="1" stopColor={css(look.deep)} />
        </LinearGradient>
      </Defs>
      <Path d={waterPath(body)} fill={`url(#${id})`} stroke={css(look.lit)} strokeOpacity={0.8} strokeWidth={1} />
    </Svg>
  );
}
