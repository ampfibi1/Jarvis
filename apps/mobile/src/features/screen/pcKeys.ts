import { useRef, useState } from 'react';

import type { ManualInputPayload } from '../../protocol/types';
import { later } from '../../i18n/language';

/**
 * The keys of a PC keyboard that a phone keyboard does not have. The PC takes any of them
 * from a person in control (tools/keys.py, security/policy.py); a PC before 0.13 only the
 * few in OLD_KEYS and OLD_SHORTCUTS. Enter and Backspace are those of the phone keyboard.
 */
export type Mod = 'ctrl' | 'shift' | 'alt' | 'win';
export const MODS: ReadonlyArray<{ key: Mod; label: string }> = [
  { key: 'ctrl', label: 'Ctrl' },
  { key: 'shift', label: 'Shift' },
  { key: 'alt', label: 'Alt' },
  { key: 'win', label: 'Win' },
];

interface PcKey {
  key: string;
  label: string;
}
export const OLD_KEYS: readonly PcKey[] = [
  { key: 'esc', label: 'Esc' },
];
export const MORE_KEYS: readonly PcKey[] = [
  { key: 'home', label: 'Home' },
  { key: 'end', label: 'End' },
  { key: 'pageup', label: 'PgUp' },
  { key: 'pagedown', label: 'PgDn' },
  { key: 'insert', label: 'Ins' },
  { key: 'printscreen', label: 'PrtSc' },
];
export const F_KEYS: readonly PcKey[] = Array.from({ length: 12 }, (_, i) => ({ key: `f${i + 1}`, label: `F${i + 1}` }));

/** One tap for what takes several keys on a PC. */
export interface Shortcut {
  keys: readonly string[];
  label: string;
}
export const OLD_SHORTCUTS: readonly Shortcut[] = [
  { keys: ['ctrl', 'c'], label: later('Copy') },
  { keys: ['ctrl', 'v'], label: later('Paste') },
  { keys: ['ctrl', 'z'], label: later('Undo') },
  { keys: ['ctrl', 'a'], label: later('Select all') },
];
export const SHORTCUTS: readonly Shortcut[] = [
  { keys: ['win', 'm'], label: later('Minimize all') },
  { keys: ['win', 'shift', 'm'], label: later('Bring windows back') },
  { keys: ['alt', 'tab'], label: later('Switch window') },
  { keys: ['win', 'tab'], label: later('All windows') },
  { keys: ['alt', 'f4'], label: later('Close window') },
  { keys: ['win', 'up'], label: later('Full size') },
  { keys: ['win', 'left'], label: later('Left half') },
  { keys: ['win', 'right'], label: later('Right half') },
  { keys: ['win'], label: later('Start menu') },
  { keys: ['win', 's'], label: later('Search') },
  { keys: ['win', 'e'], label: later('Files') },
  { keys: ['win', 'i'], label: later('PC settings') },
  { keys: ['ctrl', 'shift', 'esc'], label: later('Task Manager') },
  { keys: ['win', 'printscreen'], label: later('Screenshot') },
  { keys: ['ctrl', 'c'], label: later('Copy') },
  { keys: ['ctrl', 'x'], label: later('Cut') },
  { keys: ['ctrl', 'v'], label: later('Paste') },
  { keys: ['ctrl', 'z'], label: later('Undo') },
  { keys: ['ctrl', 'y'], label: later('Redo') },
  { keys: ['ctrl', 'a'], label: later('Select all') },
  { keys: ['ctrl', 's'], label: later('Save') },
  { keys: ['ctrl', 'f'], label: later('Find') },
  { keys: ['ctrl', 't'], label: later('New tab') },
  { keys: ['ctrl', 'w'], label: later('Close tab') },
  { keys: ['f5'], label: later('Reload') },
  { keys: ['ctrl', 'plus'], label: later('Zoom in') },
  { keys: ['ctrl', 'minus'], label: later('Zoom out') },
  { keys: ['volumeup'], label: later('Louder') },
  { keys: ['volumedown'], label: later('Quieter') },
  { keys: ['volumemute'], label: later('Sound off') },
  { keys: ['playpause'], label: later('Play or pause') },
];

export function press(keys: readonly string[]): ManualInputPayload {
  return keys.length === 1
    ? { tool: 'keyboard_press', args: { key: keys[0] as string } }
    : { tool: 'keyboard_hotkey', args: { keys: [...keys] } };
}

const NAMED: Record<string, string> = { ' ': 'space', '+': 'plus', '-': 'minus' };
/** The key that types this character, if a combination can use it: Ctrl and "c". */
export function keyFor(character: string): string | null {
  const c = character.toLowerCase();
  return /^[a-z0-9]$/.test(c) ? c : (NAMED[c] ?? null);
}

/** Newlines would act as Enter; the PC refuses them and other control characters. */
export const typeable = (text: string): string => text.replace(/[\p{Cc}\p{Zl}\p{Zp}]+/gu, ' ');

/**
 * What is written on the phone for the PC, and the keys held for the next one: tap Ctrl,
 * then C on either keyboard. Tap Win twice for the Windows key alone.
 */
export function usePcKeys(send: (p: ManualInputPayload) => void) {
  const [text, setText] = useState('');
  const [mods, setMods] = useState<readonly Mod[]>([]);
  const held = useRef(mods);
  held.current = mods;

  const release = () => setMods([]);
  const key = (name: string) => {
    send(press([...held.current, name]));
    release();
  };
  const mod = (m: Mod) => {
    if (!held.current.includes(m)) setMods([...held.current, m]);
    else {
      if (m === 'win' && held.current.length === 1) send(press(['win']));
      setMods(held.current.filter((x) => x !== m));
    }
  };
  const change = (next: string) => {
    const added = next.length === text.length + 1 && next.startsWith(text) ? keyFor(next.slice(-1)) : null;
    if (held.current.length && added) key(added);
    else setText(next);
  };
  const type = () => {
    const clean = typeable(text);
    // Nothing written: the phone's own Enter is the Enter of the PC.
    if (!clean) return key('enter');
    send({ tool: 'keyboard_type', args: { text: clean } });
    setText('');
  };
  /** With nothing written, the Backspace of the phone is the one of the PC. */
  const pressed = (name: string) => {
    if (name === 'Backspace' && !text) key('backspace');
  };
  const shortcut = (keys: readonly string[]) => {
    send(press(keys));
    release();
  };
  /** Text that did not arrive is not to be written again, unless there is something new. */
  const giveBack = (lost: string) => setText((now) => now || lost);

  return { text, mods, key, mod, change, type, pressed, shortcut, giveBack, release };
}
export type PcKeys = ReturnType<typeof usePcKeys>;
