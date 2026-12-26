/**
 * Voice activity from the recorder's level meter (dBFS, about -160..0). Rooms, phones and
 * voices differ by 30 dB, so it goes by the difference: speech is well above the noise of
 * the room, and the end is a drop well below the voice itself. Pure, so it is unit tested.
 */
export const END_SILENCE_MS = 1000;
export const NO_SPEECH_TIMEOUT_MS = 15_000;
export const MAX_UTTERANCE_MS = 30_000;
/** Speech is this much above the room, and never quieter than QUIETEST_DB. */
const ABOVE_ROOM_DB = 9;
const QUIETEST_DB = -52;
/** A pause is this much below the voice, or nearly as quiet as the room. */
const BELOW_VOICE_DB = 18;
const NEAR_ROOM_DB = 6;
const MIN_SPEECH_MS = 250;
/** Until there was a quiet moment. */
const FIRST_ROOM_DB = -50;
/** A fan that is switched on becomes part of the room after a few seconds. */
const ROOM_RISES_DB_PER_S = 3;
const VOICE_SINKS_DB_PER_S = 3;
/** A meter that shows nothing at all: some browsers do not let a page measure. */
const DEAD_DB = -120;
export const DEAD_METER_MS = 2000;

export type VadState = 'waiting' | 'speaking' | 'done' | 'no_speech';

export class SilenceDetector {
  private startedAt: number | null = null;
  private last = 0;
  private speechMs = 0;
  private spokeAt: number | null = null;
  private quietSince: number | null = null;
  private voice = -160;
  private alive = false;
  state: VadState = 'waiting';

  /** `room`: how loud it was around the sentence before. */
  constructor(public room = FIRST_ROOM_DB) {}

  /** The meter never moved. Then nobody can tell when somebody speaks. */
  isDead(now: number): boolean {
    return !this.alive && this.startedAt !== null && now - this.startedAt >= DEAD_METER_MS;
  }

  feed(db: number | undefined, now: number): VadState {
    if (this.state === 'done' || this.state === 'no_speech') return this.state;
    if (this.startedAt === null) this.startedAt = this.last = now;
    const level = typeof db === 'number' && Number.isFinite(db) ? db : -160;
    const passed = now - this.last;
    this.last = now;
    if (level > DEAD_DB) {
      this.alive = true;
      this.room = Math.max(-80, Math.min(level, this.room + (ROOM_RISES_DB_PER_S * passed) / 1000));
    }

    if (this.spokeAt === null) {
      const loud = level >= Math.max(this.room + ABOVE_ROOM_DB, QUIETEST_DB);
      // Between two syllables it is quiet for a moment.
      this.speechMs = Math.max(0, this.speechMs + (loud ? passed : -passed / 2));
      if (loud) this.voice = Math.max(this.voice, level);
      if (this.speechMs >= MIN_SPEECH_MS) {
        this.spokeAt = now;
        this.state = 'speaking';
      } else if (now - this.startedAt >= NO_SPEECH_TIMEOUT_MS) {
        this.state = 'no_speech';
      }
      return this.state;
    }

    this.voice = Math.max(level, this.voice - (VOICE_SINKS_DB_PER_S * passed) / 1000);
    if (now - this.spokeAt >= MAX_UTTERANCE_MS) {
      this.state = 'done';
    } else if (level < Math.max(this.voice - BELOW_VOICE_DB, this.room + NEAR_ROOM_DB)) {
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
