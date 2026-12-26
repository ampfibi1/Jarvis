import * as Speech from 'expo-speech';

/**
 * Not every device tells when it has spoken: one without voices, the browser inside
 * another app, or Chrome after a long text. Without these limits JARVIS would wait for
 * ever. The second one is slower than any voice.
 */
const SPEECH_BEGINS_MS = 5_000;
const speechEndsMs = (text: string) => 5_000 + text.length * 250;
export const quiet = () => void Speech.stop().catch(() => undefined);

export interface Speaker {
  /** Read this out after what is being said. */
  add: (text: string) => void;
  /** Nothing more comes: `onEnd` follows the last word. */
  close: () => void;
  stop: () => void;
  /** Everything so far, to tell JARVIS's own voice from the user's. */
  readonly said: string;
}

/** Reads out one part after the other, so the first can be heard while the rest is written. */
export function createSpeaker(ready: Promise<unknown>, voice: (text: string) => string, onEnd: () => void): Speaker {
  const queue: string[] = [];
  let said = '';
  let started = false;
  let speaking = false;
  let closed = false;
  let over = false;
  let timer: ReturnType<typeof setTimeout> | undefined;

  const next = () => {
    if (over || speaking || !started) return;
    const text = queue.shift();
    if (text === undefined) {
      if (closed) {
        over = true;
        onEnd();
      }
      return;
    }
    speaking = true;
    let spoken = false;
    const done = () => {
      if (spoken || over) return;
      spoken = true;
      clearTimeout(timer);
      speaking = false;
      next();
    };
    const waitFor = (ms: number) => {
      clearTimeout(timer);
      if (spoken || over) return;
      timer = setTimeout(() => {
        quiet();
        done();
      }, ms);
    };
    waitFor(SPEECH_BEGINS_MS);
    Speech.speak(text.slice(0, Speech.maxSpeechInputLength), {
      language: voice(text),
      rate: 1.05,
      onStart: () => waitFor(speechEndsMs(text)),
      onDone: done,
      onStopped: () => undefined,
      onError: done,
    });
  };
  quiet(); // a newer message replaces one still being read out
  void ready
    .catch(() => undefined)
    .then(() => {
      started = true;
      next();
    });
  return {
    add: (text) => {
      if (!text.trim() || over) return;
      said += ` ${text}`;
      queue.push(text);
      next();
    },
    close: () => {
      closed = true;
      next();
    },
    stop: () => {
      over = true;
      clearTimeout(timer);
      quiet();
    },
    get said() {
      return said;
    },
  };
}

/** The finished sentences at the beginning of a text that is still being written. */
export function sentences(text: string): { ready: string; rest: string } {
  const m = /^[\s\S]*(?:[.!?؟](?=\s)|[।。！？\n])/.exec(text);
  return { ready: m?.[0] ?? '', rest: text.slice(m?.[0].length ?? 0) };
}
