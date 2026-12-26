import { fetch } from 'expo/fetch';
import { useSyncExternalStore } from 'react';

import * as storage from '../../services/secureStorage';
import { later } from '../../i18n/language';

/**
 * An AI key on this device, for quick answers: a question goes straight from here to the
 * AI and back, without the PC in between and without a picture of its screen. Whatever
 * needs the PC still goes to the PC. The key stays on this device: the PC and the relay
 * never see it, and it is not written to any log.
 */
export type Service = 'gemini' | 'openrouter';
export const SERVICES: Record<Service, { name: string; page: string }> = {
  gemini: { name: 'Google Gemini', page: 'https://aistudio.google.com/apikey' },
  openrouter: { name: 'OpenRouter', page: 'https://openrouter.ai/settings/keys' },
};
const GEMINI = 'https://generativelanguage.googleapis.com/v1beta';
const OPENROUTER = 'https://openrouter.ai/api/v1';
/** The fastest first; the next one when it is full (each has its own free limit). */
const GEMINI_MODELS = ['gemini-3.5-flash-lite', 'gemini-3.1-flash-lite', 'gemini-3.8-flash'];

export interface Turn {
  you: string;
  jarvis: string;
}

/** By how the keys begin, as on the PC (security/secrets.py). */
export function serviceOf(key: string): Service | null {
  if (key.startsWith('sk-or-')) return 'openrouter';
  return /^(AIza|AQ\.)/.test(key) ? 'gemini' : null;
}

const KEY = 'jarvis.ai_key';
let key: string | null = null;
const listeners = new Set<() => void>();
function use(next: string | null): void {
  key = next;
  for (const f of listeners) f();
}
export const phoneService = (): Service | null => (key ? serviceOf(key) : null);
export async function loadPhoneKey(): Promise<void> {
  use(await storage.getItem(KEY).catch(() => null));
}
export async function removePhoneKey(): Promise<void> {
  await storage.deleteItem(KEY);
  use(null);
}
export function usePhoneService(): Service | null {
  return useSyncExternalStore(
    (f) => {
      listeners.add(f);
      return () => listeners.delete(f);
    },
    phoneService,
    phoneService,
  );
}

const headers = (k: string): Record<string, string> =>
  serviceOf(k) === 'gemini' ? { 'x-goog-api-key': k } : { Authorization: `Bearer ${k}` };

/** Asks the service whether the key is good, then keeps it. */
export async function savePhoneKey(typed: string): Promise<void> {
  const k = typed.trim();
  const service = serviceOf(k);
  if (!service) throw new Error(later('This is not a Gemini or OpenRouter key.'));
  const url = service === 'gemini' ? `${GEMINI}/models?pageSize=1` : `${OPENROUTER}/key`;
  const res = await fetch(url, { headers: headers(k) }).catch(() => null);
  if (!res) throw new Error(later('The AI service could not be reached.'));
  if ([400, 401, 403].includes(res.status)) throw new Error(later('The AI service does not accept this key.'));
  if (!res.ok) throw new Error(later('The AI service could not be reached.'));
  await storage.setItem(KEY, k);
  use(k);
}

/** What the AI writes when the PC has to do it. */
const PC = '<PC>';
const RULES = `You are JARVIS, the voice assistant of a person and their PC. Your words are read aloud: \
answer in one to three short sentences, without lists or formatting, in the language the person speaks.
You are only the quick part of JARVIS and cannot see or do anything. The part on the PC can: it opens and \
uses programs, reads the screen, types, searches the web, and remembers things about the person.
Begin with ${PC} when the PC part is needed: something is to be done, opened, found, written, remembered or \
looked up; it is about the screen, a file, a program or the person; or it depends on news, weather, prices or \
anything else that changes. After ${PC} repeat the request in the person's own words and language, with words \
such as "it" or "that" replaced by what they mean, and nothing else. Never say that you did something.`;

/** Clearly work for the PC: asking first would only make it slower. */
const WORK =
  /^(please |jarvis,? |can you |could you )*(open|close|start|launch|run|play|pause|type|write|click|press|scroll|minimi[sz]e|maximi[sz]e|search|google|save|delete|send|show|go to|switch|turn|take|copy|paste|remember)\b/i;
export const isWork = (text: string): boolean => WORK.test(text.trim());

export type Answer = { kind: 'said'; text: string } | { kind: 'pc'; request: string };

/** Each piece of a server-sent event stream. */
async function* events(body: ReadableStream<Uint8Array>): AsyncGenerator<string> {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  let rest = '';
  for (;;) {
    const { done, value } = await reader.read();
    rest += done ? '\n' : decoder.decode(value, { stream: true });
    const lines = rest.split(/\r?\n/);
    rest = lines.pop() ?? '';
    for (const line of lines) if (line.startsWith('data:')) yield line.slice(5).trim();
    if (done) return;
  }
}

interface Piece {
  candidates?: Array<{ content?: { parts?: Array<{ text?: string; thought?: boolean }> } }>;
  choices?: Array<{ delta?: { content?: string | null } }>;
}
function words(data: string): string {
  try {
    const piece = JSON.parse(data) as Piece;
    const parts = piece.candidates?.[0]?.content?.parts;
    if (parts) return parts.map((p) => (p.thought ? '' : (p.text ?? ''))).join('');
    return piece.choices?.[0]?.delta?.content ?? '';
  } catch {
    return ''; // "[DONE]"
  }
}

function open(k: string, model: string, text: string, before: readonly Turn[], signal: AbortSignal) {
  const rules = `${RULES}\nNow it is ${new Date().toString()}.`;
  const talk = [...before.flatMap((x) => [x.you, x.jarvis]), text];
  const post = (url: string, body: object) =>
    fetch(url, {
      method: 'POST',
      headers: { ...headers(k), 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
      signal,
    });
  if (serviceOf(k) === 'gemini') {
    return post(`${GEMINI}/models/${model}:streamGenerateContent?alt=sse`, {
      systemInstruction: { parts: [{ text: rules }] },
      contents: talk.map((x, i) => ({ role: i % 2 ? 'model' : 'user', parts: [{ text: x }] })),
      generationConfig: { maxOutputTokens: 1000, thinkingConfig: { thinkingLevel: 'low' } },
    });
  }
  return post(`${OPENROUTER}/chat/completions`, {
    model,
    stream: true,
    max_tokens: 1000,
    messages: [
      { role: 'system', content: rules },
      ...talk.map((x, i) => ({ role: i % 2 ? 'assistant' : 'user', content: x })),
    ],
  });
}

/** No first word after this: the PC is asked instead. */
export const FIRST_WORD_MS = 6000;

/**
 * Answers a question at once. `onText` gets the answer so far, again and again, but only
 * when it is one: a request for the PC is never shown or read out.
 */
export async function askPhoneAi(
  text: string,
  before: readonly Turn[],
  onText: (soFar: string) => void,
  signal: AbortSignal,
): Promise<Answer> {
  const k = key;
  if (!k) throw new Error('no key');
  const ctrl = new AbortController();
  const abort = () => ctrl.abort();
  if (signal.aborted) abort();
  signal.addEventListener('abort', abort);
  const timer = setTimeout(abort, FIRST_WORD_MS);
  try {
    for (const model of serviceOf(k) === 'gemini' ? GEMINI_MODELS : ['openrouter/free']) {
      const res = await open(k, model, text, before, ctrl.signal);
      if (!res.ok || !res.body) {
        // Full, gone or overloaded: another model may answer. A refused key will not.
        if ([401, 403].includes(res.status)) break;
        continue;
      }
      let all = '';
      for await (const data of events(res.body)) {
        all += words(data);
        const now = all.trimStart();
        if (!now) continue;
        clearTimeout(timer);
        if (!PC.startsWith(now.slice(0, PC.length))) onText(now);
      }
      const whole = all.trim();
      if (whole.startsWith(PC)) return { kind: 'pc', request: whole.slice(PC.length).trim() };
      if (whole) return { kind: 'said', text: whole };
    }
    throw new Error('no answer');
  } finally {
    clearTimeout(timer);
    signal.removeEventListener('abort', abort);
  }
}
