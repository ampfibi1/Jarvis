/**
 * Voice activity from the recorder's level meter (dBFS, about -160..0).
 * Speech starts when the level stays above SPEECH_DB; the utterance ends after
 * END_SILENCE_MS below SILENCE_DB. Pure, so it is unit tested.
 */
export const SPEECH_DB = -38;
export const SILENCE_DB = -45;
export const END_SILENCE_MS = 1200;
export const NO_SPEECH_TIMEOUT_MS = 15_000;
export const MAX_UTTERANCE_MS = 30_000;
const MIN_SPEECH_MS = 250;

export type VadState = 'waiting' | 'speaking' | 'done' | 'no_speech';

export class SilenceDetector {
  private startedAt: number | null = null;
  private speechSince: number | null = null;
  private heardSpeech = false;
  private quietSince: number | null = null;
  state: VadState = 'waiting';

  feed(db: number | undefined, now: number): VadState {
    if (this.state === 'done' || this.state === 'no_speech') return this.state;
    if (this.startedAt === null) this.startedAt = now;
    const level = typeof db === 'number' && Number.isFinite(db) ? db : -160;

    if (!this.heardSpeech) {
      if (level >= SPEECH_DB) {
        if (this.speechSince === null) this.speechSince = now;
        if (now - this.speechSince >= MIN_SPEECH_MS) {
          this.heardSpeech = true;
          this.state = 'speaking';
        }
      } else {
        this.speechSince = null;
      }
      if (!this.heardSpeech && now - this.startedAt >= NO_SPEECH_TIMEOUT_MS) {
        this.state = 'no_speech';
      }
      return this.state;
    }

    if (now - this.startedAt >= MAX_UTTERANCE_MS) {
      this.state = 'done';
    } else if (level < SILENCE_DB) {
      if (this.quietSince === null) this.quietSince = now;
      if (now - this.quietSince >= END_SILENCE_MS) this.state = 'done';
    } else {
      this.quietSince = null;
    }
    return this.state;
  }
}

/** "Already prepared" means a previous prepare was never followed by record/stop. */
export function isAlreadyPrepared(e: unknown): boolean {
  return /already.*prepared/i.test(e instanceof Error ? e.message : String(e));
}
