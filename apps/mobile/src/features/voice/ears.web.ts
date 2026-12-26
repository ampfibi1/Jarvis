import type { RawEars, StartEars } from './live';

/** The part of the browsers' SpeechRecognition that is used here. */
interface Recognition {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  onresult: ((e: { results: ArrayLike<ArrayLike<{ transcript: string }> & { isFinal: boolean }> }) => void) | null;
  onerror: ((e: { error: string }) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  abort: () => void;
}
type Maker = new () => Recognition;

function maker(): Maker | undefined {
  const w = window as unknown as { SpeechRecognition?: Maker; webkitSpeechRecognition?: Maker };
  return w.SpeechRecognition ?? w.webkitSpeechRecognition;
}

/** Chrome and Safari have it, Firefox and Edge on a phone do not. */
export const earsThere = (): boolean => typeof window !== 'undefined' && maker() !== undefined;

/** The browser asks by itself when it begins. */
export const mayListen = async (): Promise<boolean> => true;

export { IS_ANDROID as BEEPS } from './platform';

export const startEars: StartEars = (language, on): RawEars => {
  const Made = maker();
  if (!Made) throw new Error('no speech recognition');
  const ears = new Made();
  ears.lang = language;
  ears.interimResults = true;
  ears.continuous = false;
  ears.onresult = (e) => {
    const parts = Array.from(e.results);
    on.words(parts.map((p) => p[0]?.transcript ?? '').join(''), parts.every((p) => p.isFinal));
  };
  ears.onerror = (e) => on.end(e.error);
  ears.onend = () => on.end(null);
  ears.start();
  return {
    stop: () => {
      ears.onresult = ears.onerror = ears.onend = null;
      ears.abort();
    },
  };
};
