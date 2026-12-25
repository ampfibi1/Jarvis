import { Platform, type TextStyle, type ViewStyle } from 'react-native';

/**
 * The one design system of the app; the Windows window uses the same values (gui.py).
 * Neutral graphite for every surface and word. Colour is rare: the talk button is water,
 * STOP is red, and small dots say how things are.
 */
export const colors = {
  /** Beside the page: sidebar and panels. */
  deep: '#08090a',
  bg: '#0c0d0f',
  card: '#131417',
  /** A step up: inputs, quiet buttons, the row you are on. */
  cardHi: '#1c1d21',
  hover: '#25272c',
  border: 'rgba(236, 238, 242, 0.09)',
  borderHi: 'rgba(236, 238, 242, 0.18)',

  text: '#ecedf0',
  secondary: '#aaadb5',
  muted: '#8b8f98',

  /** The main action of a page: light, so it needs no colour. */
  primary: '#ecedf0',
  primaryHover: '#ffffff',
  onPrimary: '#0e0f11',

  /** Water. Only for links, focus and "now running". */
  accent: '#62d2e8',
  accentSoft: 'rgba(98, 210, 232, 0.12)',
  green: '#4cc38a',
  greenSoft: 'rgba(76, 195, 138, 0.13)',
  amber: '#e8b45a',
  amberSoft: 'rgba(232, 180, 90, 0.12)',
  red: '#d9363e',
  redHover: '#c22b33',
  redSoft: 'rgba(229, 72, 77, 0.13)',
  /** Red words on the dark background (the button red is too dark to read). */
  redText: '#ff9092',
};

/** See-through surfaces, for controls that float above something else. */
export const glass = {
  tint: 'rgba(22, 23, 27, 0.74)',
  border: 'rgba(236, 238, 242, 0.14)',
  /** When the system asks for less transparency. */
  solid: '#1c1d21',
};

export const space = { xs: 4, sm: 8, md: 12, lg: 16, xl: 24, xxl: 32 };

/** Keys and tags, controls, cards, floating panels. */
export const radius = { sm: 6, md: 9, lg: 14, xl: 20, pill: 999 };

/**
 * Geist has Latin and Cyrillic letters. Every other script comes from the system: phones
 * look it up by themselves, browsers need the list.
 */
const family = (name: string, rest: string): TextStyle => ({
  fontFamily: Platform.OS === 'web' ? `${name}, ${rest}` : name,
});
const SANS = 'system-ui, -apple-system, "Segoe UI", Roboto, "Nirmala UI", "Noto Sans", sans-serif';
export const font = {
  regular: family('Geist_400Regular', SANS),
  medium: family('Geist_500Medium', SANS),
  mono: family('GeistMono_400Regular', 'ui-monospace, Consolas, Menlo, monospace'),
};

/** Size and brightness make the order; there are only two weights. */
export const type = {
  title: { ...font.medium, color: colors.text, fontSize: 20, lineHeight: 28 },
  heading: { ...font.medium, color: colors.text, fontSize: 15, lineHeight: 20 },
  body: { ...font.regular, color: colors.text, fontSize: 15, lineHeight: 22 },
  secondary: { ...font.regular, color: colors.secondary, fontSize: 14, lineHeight: 20 },
  small: { ...font.regular, color: colors.muted, fontSize: 13, lineHeight: 18 },
  mono: { ...font.mono, color: colors.secondary, fontSize: 13, lineHeight: 20 },
} satisfies Record<string, TextStyle>;

/** The one curve and its times (ms). */
export const motion = { fast: 140, enter: 280, curve: [0.22, 1, 0.36, 1] as const };

/** Colour changes under the mouse are eased in browsers; touch screens have no hover. */
export const EASE = (Platform.OS === 'web'
  ? {
      transitionProperty: 'background-color, border-color, opacity, transform',
      transitionDuration: `${motion.fast}ms`,
      transitionTimingFunction: `cubic-bezier(${motion.curve.join(', ')})`,
    }
  : {}) as ViewStyle;
