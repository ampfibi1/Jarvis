import { ExpoSpeechRecognitionModule as Recognizer } from 'expo-speech-recognition';

import type { RawEars, StartEars } from './live';

/** The speech recognition of the phone itself: Google's on Android, Apple's on an iPhone. */
export function earsThere(): boolean {
  try {
    return Recognizer.isRecognitionAvailable();
  } catch {
    return false; // then the sentence is recorded
  }
}

export async function mayListen(): Promise<boolean> {
  return (await Recognizer.requestPermissionsAsync()).granted;
}

/** Android makes a sound each time it begins to listen. */
export { IS_ANDROID as BEEPS } from './platform';

/** The phone has only one recogniser. Its last words about a sentence before are not for the next. */
let last: Promise<unknown> = Promise.resolve();
const ENDS_MS = 1000;

export const startEars: StartEars = (language, on): RawEars => {
  let subs: Array<{ remove: () => void }> = [];
  let stopped = false;
  let running = false;
  const off = () => {
    for (const s of subs) s.remove();
    subs = [];
  };
  void last.then(() => {
    if (stopped) return;
    subs = [
      Recognizer.addListener('result', (e) => on.words(e.results[0]?.transcript ?? '', e.isFinal)),
      Recognizer.addListener('volumechange', (e) => on.level(Math.min(1, Math.max(0, (e.value + 2) / 10)))),
      Recognizer.addListener('error', (e) => on.end(e.error)),
      Recognizer.addListener('end', () => {
        running = false;
        on.end(null);
      }),
    ];
    running = true;
    try {
      Recognizer.start({
        lang: language,
        interimResults: true,
        continuous: false,
        volumeChangeEventOptions: { enabled: true, intervalMillis: 150 },
        // JARVIS may be speaking at the same time: without its own voice in the microphone.
        iosVoiceProcessingEnabled: true,
        iosCategory: {
          category: 'playAndRecord',
          categoryOptions: ['defaultToSpeaker', 'allowBluetooth'],
          mode: 'voiceChat',
        },
      });
    } catch {
      running = false;
      on.end('start-failed');
    }
  });
  return {
    stop: () => {
      if (stopped) return;
      stopped = true;
      off();
      if (!running) return;
      last = new Promise<void>((over) => {
        const end = Recognizer.addListener('end', () => done());
        const timer = setTimeout(() => done(), ENDS_MS);
        const done = () => {
          clearTimeout(timer);
          end.remove();
          over();
        };
      });
      Recognizer.abort();
    },
  };
};
