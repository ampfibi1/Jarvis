import { useEffect, useId, useMemo, useRef, useState } from 'react';
import { Animated, Easing, Image, Platform, StyleSheet, View } from 'react-native';
import Svg, { Circle, Defs, Ellipse, LinearGradient, Path, RadialGradient, Stop } from 'react-native-svg';

import { useReducedMotion } from './useAccessibility';
import { litPath, mix, wavePath } from './wave';

/** Animations run on the UI thread, so a busy app never makes the water stutter. */
export const NATIVE = Platform.OS !== 'web';

const DEEP = '#04222c';
/** The net of light under water; repeats sideways (scripts/make_caustics.py). */
const CAUSTICS = require('../../assets/caustics.png');

/**
 * Seen a little from above: the far edge with the lit surface in front of it, then the
 * near side, which gets darker with depth. They slide in opposite directions.
 */
const LAYERS = [
  { near: false, pace: 1.7, phase: 0.4, drop: 0, swell: 0.045, back: true },
  { near: true, pace: 1, phase: 4, drop: 0.12, swell: 0.07, back: false },
];

/**
 * Flowing water that fills its parent up to `fill` (0..1). `level` lifts it with the
 * voice. The parent sets the shape and clips it. Still when motion is reduced.
 */
export function Water({
  color,
  fill,
  period = 2600,
  level,
  deep = DEEP,
  light = 1,
}: {
  color: string;
  /** The colour far below the surface. */
  deep?: string;
  /** How clearly light plays in it; less behind words. */
  light?: number;
  fill: number;
  /** Milliseconds for one swell to pass. */
  period?: number;
  level?: Animated.Value;
}) {
  const still = useReducedMotion();
  const [size, setSize] = useState({ w: 0, h: 0 });
  const height = useRef(new Animated.Value(fill)).current;

  useEffect(() => {
    Animated.timing(height, {
      toValue: fill,
      duration: still ? 0 : 500,
      easing: Easing.out(Easing.cubic),
      useNativeDriver: NATIVE,
    }).start();
  }, [fill, height, still]);

  // The whole surface leans to and fro, as water in a ball does when you carry it.
  const lean = useLoop(period * 1.7, still, true);
  const calm = useRef(new Animated.Value(0)).current;
  const lift = Animated.add(height, Animated.multiply(still || !level ? calm : level, 0.3));
  return (
    <View
      pointerEvents="none"
      style={StyleSheet.absoluteFill}
      onLayout={(e) => setSize({ w: e.nativeEvent.layout.width, h: e.nativeEvent.layout.height })}
    >
      {size.w > 0 ? (
        <Animated.View
          style={{
            position: 'absolute',
            left: -size.w * 0.25,
            width: size.w * 1.5,
            top: 0,
            height: size.h * 1.3,
            transform: [
              { translateY: lift.interpolate({ inputRange: [0, 1.3], outputRange: [size.h, -size.h * 0.3] }) },
              { rotate: lean.interpolate({ inputRange: [0, 1], outputRange: ['-3.5deg', '3.5deg'] }) },
            ],
          }}
        >
          {LAYERS.map((layer, i) => (
            <Layer key={i} {...layer} color={color} deep={deep} width={size.w * 1.5} height={size.h} period={period} still={still} />
          ))}
          <Light width={size.w * 1.5} height={size.h} period={period * 3.1} opacity={0.26 * light} still={still} />
          <Light width={size.w * 1.5} height={size.h} period={period * 4.3} opacity={0.2 * light} still={still} back />
          {still || period > 3000
            ? null
            : BUBBLES.map((b, i) => <Bubble key={i} {...b} width={size.w} height={size.h} period={period} />)}
        </Animated.View>
      ) : null}
    </View>
  );
}

/** Runs 0 to 1 for ever; with `swing` it goes back the same way, slowing at the ends. */
function useLoop(duration: number, still: boolean, swing = false): Animated.Value {
  const value = useRef(new Animated.Value(swing ? 0.5 : 0)).current;
  useEffect(() => {
    if (still) return;
    const go = (toValue: number) =>
      Animated.timing(value, {
        toValue,
        duration,
        easing: swing ? Easing.inOut(Easing.sin) : Easing.linear,
        useNativeDriver: NATIVE,
      });
    value.setValue(0);
    const loop = Animated.loop(swing ? Animated.sequence([go(1), go(0)]) : go(1));
    loop.start();
    return () => loop.stop();
  }, [value, duration, still, swing]);
  return value;
}

/** Light that plays in the water. Two of them slide against each other. */
function Light({
  width,
  height,
  period,
  opacity,
  still,
  back = false,
}: {
  width: number;
  height: number;
  period: number;
  opacity: number;
  still: boolean;
  back?: boolean;
}) {
  const slide = useLoop(period, still);
  const tile = Math.max(width, height * 1.6);
  return (
    <Animated.View
      style={{
        position: 'absolute',
        top: height * 0.17,
        left: 0,
        flexDirection: 'row',
        opacity,
        transform: [
          { translateX: slide.interpolate({ inputRange: [0, 1], outputRange: back ? [-tile, 0] : [0, -tile] }) },
        ],
      }}
    >
      {[0, 1].map((i) => (
        <Image key={i} source={CAUSTICS} style={{ width: tile, height: height * 0.9 }} resizeMode="stretch" />
      ))}
    </Animated.View>
  );
}

const BUBBLES = [
  { at: 0.3, size: 4, pace: 1.1 },
  { at: 0.62, size: 3, pace: 0.8 },
  { at: 0.76, size: 5, pace: 1.5 },
];

function Bubble({
  at,
  size,
  pace,
  width,
  height,
  period,
}: (typeof BUBBLES)[number] & { width: number; height: number; period: number }) {
  const rise = useLoop(period * pace, false);
  return (
    <Animated.View
      style={{
        position: 'absolute',
        left: width * (0.25 + at),
        top: 0,
        width: size,
        height: size,
        borderRadius: size / 2,
        borderWidth: 1,
        borderColor: 'rgba(255, 255, 255, 0.7)',
        opacity: rise.interpolate({ inputRange: [0, 0.15, 0.85, 1], outputRange: [0, 1, 1, 0] }),
        transform: [
          { translateY: rise.interpolate({ inputRange: [0, 1], outputRange: [height * 0.75, height * 0.24] }) },
          { translateX: rise.interpolate({ inputRange: [0, 0.3, 0.7, 1], outputRange: [0, 3, -2, 1] }) },
        ],
      }}
    />
  );
}

function Layer({
  near,
  pace,
  phase,
  drop,
  swell,
  back,
  color,
  deep,
  width,
  height,
  period,
  still,
}: (typeof LAYERS)[number] & { color: string; deep: string; width: number; height: number; period: number; still: boolean }) {
  const slide = useLoop(period * pace, still);

  // Wider than the shape, or the swell would look like a sawtooth in a small one.
  const length = Math.max(width * 1.05, 90);
  const tall = height * 1.3;
  const id = useSvgId();
  const { body, lit } = useMemo(
    () => ({
      body: wavePath(length, tall, height * swell, phase),
      lit: litPath(length, height * swell, phase),
    }),
    [length, tall, height, swell, phase],
  );
  return (
    <Animated.View
      style={{
        position: 'absolute',
        top: height * drop,
        left: 0,
        transform: [
          { translateX: slide.interpolate({ inputRange: [0, 1], outputRange: back ? [-length, 0] : [0, -length] }) },
        ],
      }}
    >
      <Svg width={length * 2} height={tall}>
        <Defs>
          {near ? (
            <LinearGradient id={id} x1="0" y1="0" x2="0" y2="1">
              <Stop offset="0" stopColor={mix(color, '#ffffff', 0.2)} stopOpacity={0.85} />
              <Stop offset="0.14" stopColor={mix(color, deep, 0.3)} stopOpacity={0.86} />
              <Stop offset="0.36" stopColor={mix(color, deep, 0.78)} stopOpacity={0.92} />
              <Stop offset="1" stopColor={deep} stopOpacity={0.95} />
            </LinearGradient>
          ) : (
            <LinearGradient id={id} x1="0" y1="0" x2="0" y2="1">
              <Stop offset="0" stopColor={mix(color, deep, 0.45)} stopOpacity={0.6} />
              <Stop offset="0.2" stopColor={mix(color, '#ffffff', 0.35)} stopOpacity={0.8} />
            </LinearGradient>
          )}
        </Defs>
        <Path d={body} fill={`url(#${id})`} stroke="#ffffff" strokeOpacity={near ? 0.35 : 0.25} strokeWidth={1} />
        {near ? (
          <Path d={lit} fill="none" stroke="#ffffff" strokeOpacity={0.85} strokeWidth={1.8} strokeLinecap="round" />
        ) : null}
      </Svg>
    </Animated.View>
  );
}

/** Gradient names are shared by the whole page in browsers, so each needs its own. */
function useSvgId(): string {
  return `w${useId().replace(/[^A-Za-z0-9]/g, '')}`;
}

/**
 * The clear ball around the water, `size` wide: a gloss at the top left, a bright rim,
 * a darker edge where thick glass bends the light, and shade behind the icon.
 */
export function GlassBall({ size, shade = DEEP }: { size: number; shade?: string }) {
  const id = useSvgId();
  const r = size / 2;
  return (
    <View pointerEvents="none" style={StyleSheet.absoluteFill}>
      <Svg width={size} height={size}>
        <Defs>
          <RadialGradient id={`${id}e`} cx="0.5" cy="0.5" r="0.5">
            <Stop offset="0.7" stopColor={shade} stopOpacity={0} />
            <Stop offset="1" stopColor={shade} stopOpacity={0.6} />
          </RadialGradient>
          <RadialGradient id={`${id}i`} cx="0.5" cy="0.5" r="0.34">
            <Stop offset="0.35" stopColor={shade} stopOpacity={0.55} />
            <Stop offset="1" stopColor={shade} stopOpacity={0} />
          </RadialGradient>
          <RadialGradient id={`${id}g`} cx="0.5" cy="0.5" r="0.5">
            <Stop offset="0" stopColor="#ffffff" stopOpacity={0.85} />
            <Stop offset="1" stopColor="#ffffff" stopOpacity={0} />
          </RadialGradient>
          <LinearGradient id={`${id}r`} x1="0.1" y1="0" x2="0.9" y2="1">
            <Stop offset="0" stopColor="#ffffff" stopOpacity={0.95} />
            <Stop offset="0.5" stopColor="#ffffff" stopOpacity={0.25} />
            <Stop offset="1" stopColor="#ffffff" stopOpacity={0.65} />
          </LinearGradient>
        </Defs>
        <Circle cx={r} cy={r} r={r} fill={`url(#${id}e)`} />
        <Circle cx={r} cy={r} r={r} fill={`url(#${id}i)`} />
        <Ellipse
          cx={r * 0.66}
          cy={r * 0.36}
          rx={r * 0.4}
          ry={r * 0.17}
          fill={`url(#${id}g)`}
          transform={`rotate(-28 ${r * 0.66} ${r * 0.36})`}
        />
        <Circle cx={r} cy={r} r={r - 0.75} fill="none" stroke={`url(#${id}r)`} strokeWidth={1.5} />
      </Svg>
    </View>
  );
}
