import { useSyncExternalStore } from 'react';
import { I18nManager, Platform, type TextStyle, type ViewStyle } from 'react-native';

import * as storage from '../services/secureStorage';
import words from './words.json';

/**
 * The language JARVIS is set to on this device: for the words of the app, for what it
 * listens for, and for its answers. Without a choice JARVIS understands and answers any
 * language, and the app itself is in English.
 *
 * In the code the words stay English: t('Settings'). words.json has the others; it is
 * shared with the PC (scripts/sync_words.py). A test fails when one is missing.
 */
export const LANGUAGES = { en: 'English', es: 'Español', ar: 'العربية', hi: 'हिन्दी' } as const;
export type Chosen = keyof typeof LANGUAGES;

const COLUMNS = ['es', 'ar', 'hi'] as const;
const SAID = words.said as Record<string, string[]>; // finished messages of the PC
const TABLE: Record<string, string[]> = { ...words.shown, ...SAID };
const KEY = 'jarvis.language';

let chosen: Chosen | null = null;
const listeners = new Set<() => void>();

export const chosenLanguage = (): Chosen | null => chosen;
export const isRtl = (): boolean => chosen === 'ar';

function use(language: string | null): void {
  chosen = Object.keys(LANGUAGES).includes(language ?? '') ? (language as Chosen) : null;
  if (Platform.OS === 'web') {
    if (typeof document !== 'undefined') {
      document.documentElement.lang = chosen ?? 'en';
      document.documentElement.dir = isRtl() ? 'rtl' : 'ltr';
    }
  } else if (I18nManager.isRTL !== isRtl()) {
    I18nManager.allowRTL(isRtl());
    I18nManager.forceRTL(isRtl()); // what the system draws follows with the next start
  }
  for (const f of listeners) f();
}

export async function loadLanguage(): Promise<void> {
  // Places in a picture are counted from its left in every language.
  if (Platform.OS !== 'web') I18nManager.swapLeftAndRightInRTL(false);
  use(await storage.getItem(KEY).catch(() => null));
}

export async function setLanguage(language: Chosen | null): Promise<void> {
  use(language);
  if (language) await storage.setItem(KEY, language);
  else await storage.deleteItem(KEY);
}

/** Draws the component again when the language changes. */
export function useLanguage(): Chosen | null {
  return useSyncExternalStore(
    (f) => {
      listeners.add(f);
      return () => listeners.delete(f);
    },
    chosenLanguage,
    chosenLanguage,
  );
}

type Values = Record<string, string | number>;

/** This text in the chosen language, with {name} filled in. */
export function t(text: string, values: Values = {}): string {
  const column = COLUMNS.indexOf(chosen as (typeof COLUMNS)[number]);
  const own = column < 0 ? text : (TABLE[text]?.[column] ?? text);
  return own.replace(/\{(\w+)\}/g, (all, name: string) => String(values[name] ?? all));
}

/** Marks a text that is translated later, where it is shown. */
export const later = (text: string): string => text;

let patterns: Array<{ re: RegExp; names: string[]; text: string }> | null = null;

/** A finished message of the PC, which writes English, in the chosen language. */
export function said(text: string): string {
  if (!chosen || chosen === 'en') return text;
  if (TABLE[text]) return t(text);
  const parts = text.split(' / '); // what several AI services said
  if (parts.length > 1 && parts.every((p) => said(p) !== p)) return parts.map(said).join(' / ');
  patterns ??= Object.keys(SAID)
    .filter((k) => k.includes('{'))
    // The most exact first; what begins with any name fits nearly everything.
    .sort((a, b) => Number(a.startsWith('{')) - Number(b.startsWith('{')) || b.length - a.length)
    .map((k) => {
      const parts = k.split(/\{(\w+)\}/);
      const re = parts.map((p, i) => (i % 2 ? '([\\s\\S]+)' : p.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'))).join('');
      return { re: new RegExp(`^${re}$`), names: parts.filter((_, i) => i % 2), text: k };
    });
  for (const p of patterns) {
    const m = p.re.exec(text);
    if (m) {
      const values = p.names.map((n, i) => {
        const value = m[i + 1] ?? '';
        return [n, n === 'error' ? said(value) : value]; // a message in a message
      });
      return t(p.text, Object.fromEntries(values));
    }
  }
  return text;
}

/** For dates and times: the chosen language with the digits of the rest of the app. */
export const locale = (): string | undefined => (chosen === 'ar' ? 'ar-u-nu-latn' : (chosen ?? undefined));

/** Left stays left, also in Arabic: the two mouse buttons, the arrow keys. */
export const fromLeft = (): ViewStyle => ({ flexDirection: isRtl() ? 'row-reverse' : 'row' });

// A phone turns left and right around by itself, a browser does not. And a browser puts an
// English name in an Arabic page on the left, because it looks at the name only.
const WEB_RTL = () => Platform.OS === 'web' && isRtl();
export const atStart = (): TextStyle => (WEB_RTL() ? { textAlign: 'right' } : {});
export const atEnd = (): TextStyle => ({ textAlign: WEB_RTL() ? 'left' : 'right' });

/** For a part of the page and for an empty text field. Only browsers know it. */
export const direction = (): object => (Platform.OS === 'web' ? { dir: isRtl() ? 'rtl' : 'ltr' } : {});
