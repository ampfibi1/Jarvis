/// <reference types="node" />
import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join } from 'node:path';

import ts from 'typescript';

const mockStored = new Map<string, string>();
jest.mock('../src/services/secureStorage', () => ({
  getItem: async (k: string) => mockStored.get(k) ?? null,
  setItem: async (k: string, v: string) => void mockStored.set(k, v),
  deleteItem: async (k: string) => void mockStored.delete(k),
}));

import { chosenLanguage, isRtl, loadLanguage, locale, said, setLanguage, t } from '../src/i18n/language';
import words from '../src/i18n/words.json';
import { TRANSCRIBE_MIME, transcribe, withType } from '../src/services/http';

const TABLE: Record<string, string[]> = { ...words.shown, ...words.said };

function sources(folder: string): string[] {
  return readdirSync(folder).flatMap((name) => {
    const path = join(folder, name);
    if (statSync(path).isDirectory()) return sources(path);
    return /\.tsx?$/.test(name) ? [path] : [];
  });
}

/** Every text in t('…') and later('…'); and where t() gets something it cannot look up. */
function used(): Set<string> {
  const texts = new Set<string>();
  for (const path of [...sources('app'), ...sources('src')]) {
    const file = ts.createSourceFile(path, readFileSync(path, 'utf8'), ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX);
    const visit = (n: ts.Node): void => {
      if (ts.isCallExpression(n) && /^(t|later)$/.test(n.expression.getText(file))) {
        const text = n.arguments[0];
        if (text && ts.isStringLiteralLike(text)) texts.add(text.text);
        if (text && ts.isTemplateExpression(text)) throw new Error(`${path}: ${text.getText(file)}`);
      }
      ts.forEachChild(n, visit);
    };
    visit(file);
  }
  return texts;
}

const blanks = (text: string) => (text.match(/\{\w+\}/g) ?? []).sort();

afterEach(() => setLanguage(null));

test('every text of the app is there in Spanish, Arabic and Hindi', () => {
  const texts = used();
  expect(texts.size).toBeGreaterThan(200);
  expect([...texts].filter((text) => !(text in TABLE))).toEqual([]);
});

test('no translation is empty or lost a value to fill in', () => {
  for (const [text, others] of Object.entries(TABLE)) {
    expect([text, others.length]).toEqual([text, 3]);
    for (const other of others) {
      expect(other.trim()).not.toBe('');
      expect([text, blanks(other)]).toEqual([text, blanks(text)]);
    }
  }
});

test('Arabic and Hindi are written in their own letters', () => {
  const same = ['PC', 'Chromebook', 'Enter', 'Backspace'];
  for (const [text, [, ar, hi]] of Object.entries(TABLE)) {
    if (!same.includes(text)) expect(ar).toMatch(/[\u0600-\u06ff]/);
    if (!same.includes(text)) expect(hi).toMatch(/[\u0900-\u097f]/);
  }
});

test('the choice is kept, and can be taken back', async () => {
  await setLanguage('es');
  expect(t('Settings')).toBe('Ajustes');
  expect(t('Run {name}', { name: 'Café' })).toBe('Ejecutar Café');
  await loadLanguage();
  expect(chosenLanguage()).toBe('es');

  await setLanguage(null);
  await loadLanguage();
  expect(chosenLanguage()).toBeNull();
  expect(t('Settings')).toBe('Settings');
});

test('a language this version does not know is no choice', async () => {
  mockStored.set('jarvis.language', 'constructor');
  await loadLanguage();
  expect(chosenLanguage()).toBeNull();
});

test('only Arabic reads from the right, with the digits of the rest', async () => {
  await setLanguage('hi');
  expect(isRtl()).toBe(false);
  await setLanguage('ar');
  expect(isRtl()).toBe(true);
  expect((1234).toLocaleString(locale())).toMatch(/1.?234/);
});

test('what the PC writes in English is shown in the chosen language', async () => {
  await setLanguage('es');
  expect(said('Stopped by emergency stop.')).toBe('Detenida por la parada de emergencia.');
  expect(said("Paused: Ana's phone took manual control.")).toBe("En pausa: Ana's phone tomó el control manual.");
  expect(said('Planner error: Gemini rejected the API key')).toBe('Error de la IA: Gemini rechazó la clave');
  for (const own of ['Tu calculadora está abierta.', 'Run the setup', 'First: open Notepad']) {
    expect(said(own)).toBe(own); // written by the AI, not a message of the PC
  }
  await setLanguage(null);
  expect(said('Stopped by emergency stop.')).toBe('Stopped by emergency stop.');
});

test('the PC learns the language beside the type of the recording', async () => {
  const sent: string[] = [];
  const upload = async (_u: string, _f: string, headers: Record<string, string>) => {
    sent.push(headers['Content-Type'] ?? '');
    return { status: 200, body: JSON.stringify({ text: 'hola', language: 'es', speech: true }) };
  };
  const ask = (language: 'es' | null) =>
    transcribe({ baseUrl: 'http://pc', credential: null } as never, 'file:///a.m4a', 10, upload as never, language);
  await ask('es').catch(() => undefined);
  await ask(null).catch(() => undefined);
  expect(sent).toEqual([`${TRANSCRIBE_MIME}; language=es`, TRANSCRIBE_MIME]);

  expect(withType({ 'Content-Type': sent[0] ?? '' }, 'audio/webm')).toEqual({
    'Content-Type': 'audio/webm; language=es',
  });
  expect(withType({ 'Content-Type': sent[1] ?? '' }, 'audio/webm')).toEqual({ 'Content-Type': 'audio/webm' });
});
