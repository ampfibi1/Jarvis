import { startEars } from './ears';

/** What a phone or a browser tells while it listens; `error` as named by the Web Speech API. */
export interface RawEvents {
  words: (text: string, final: boolean) => void;
  level: (loud: number) => void;
  end: (error: string | null) => void;
}
export interface RawEars {
  /** Nothing is told after this. */
  stop: () => void;
}
export type StartEars = (language: string, on: RawEvents) => RawEars;

/** quiet: nobody spoke. broken: this phone cannot do it, here or in this language. */
export type EarsEnd = 'quiet' | 'denied' | 'broken';
export interface LiveEvents {
  /** The sentence so far, again and again while it is spoken. */
  onWords: (text: string) => void;
  onLevel: (loud: number) => void;
  /** The whole sentence. The ears are off then. */
  onSentence: (text: string) => void;
  /** Off without a sentence. */
  onEnd: (why: EarsEnd) => void;
}
export interface Live {
  stop: () => void;
  /** Take what was heard so far as the whole sentence. */
  finish: () => void;
}

/** No new word for so long: the sentence is over. Safari never says so by itself. */
export const SETTLED_MS = 1100;
/** Enough when the words are a whole command already. */
export const SETTLED_QUICK_MS = 500;
const REASONS: Record<string, EarsEnd> = { 'not-allowed': 'denied', 'no-speech': 'quiet', aborted: 'quiet', 'speech-timeout': 'quiet' };

/** Listens for one sentence and writes it down while it is spoken. */
export function listenLive(language: string, on: LiveEvents, whole: (text: string) => boolean = () => false): Live {
  let over = false;
  let words = '';
  let timer: ReturnType<typeof setTimeout> | undefined;
  let ears: RawEars | null = null;

  const close = () => {
    over = true;
    clearTimeout(timer);
    ears?.stop();
  };
  const finish = () => {
    if (over) return;
    close();
    if (words) on.onSentence(words);
    else on.onEnd('quiet');
  };
  const end = (why: EarsEnd) => {
    if (over) return;
    if (words) return finish();
    close();
    on.onEnd(why);
  };
  try {
    ears = startEars(language, {
      words: (text, final) => {
        const now = text.trim();
        if (over || !now) return;
        if (now !== words) {
          words = now;
          on.onWords(now);
          clearTimeout(timer);
          timer = setTimeout(finish, whole(now) ? SETTLED_QUICK_MS : SETTLED_MS);
        }
        if (final) finish();
      },
      level: (loud) => {
        if (!over) on.onLevel(loud);
      },
      end: (error) => end(error === null ? 'quiet' : (REASONS[error] ?? 'broken')),
    });
  } catch {
    // Told a moment later, as everything else.
    setTimeout(() => end('broken'), 0);
  }
  return { stop: close, finish };
}
