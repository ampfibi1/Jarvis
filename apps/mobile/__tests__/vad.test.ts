import {
  DEAD_METER_MS,
  END_SILENCE_MS,
  MAX_UTTERANCE_MS,
  NO_SPEECH_TIMEOUT_MS,
  SilenceDetector,
  isAlreadyPrepared,
} from '../src/features/voice/vad';

function run(levels: Array<[number, number]>) {
  const d = new SilenceDetector();
  let s = d.state;
  for (const [t, db] of levels) s = d.feed(db, t);
  return s;
}

describe('SilenceDetector', () => {
  it('waits while quiet, then gives up', () => {
    expect(run([[0, -60], [1000, -60]])).toBe('waiting');
    expect(run([[0, -60], [NO_SPEECH_TIMEOUT_MS, -60]])).toBe('no_speech');
  });
  it('ignores a short click', () => {
    expect(run([[0, -60], [100, -20], [150, -60], [300, -60]])).toBe('waiting');
  });
  it('ends after speech then silence', () => {
    const speech: Array<[number, number]> = [];
    for (let t = 0; t <= 1000; t += 100) speech.push([t, -25]);
    expect(run(speech)).toBe('speaking');
    speech.push([1100, -60], [1100 + END_SILENCE_MS - 100, -60]);
    expect(run(speech)).toBe('speaking');
    speech.push([1100 + END_SILENCE_MS, -60]);
    expect(run(speech)).toBe('done');
  });
  it('a pause shorter than the limit does not end it', () => {
    const l: Array<[number, number]> = [[0, -20], [300, -20], [400, -60], [900, -60], [1000, -20], [1500, -20]];
    expect(run(l)).toBe('speaking');
  });
  it('caps the length', () => {
    const l: Array<[number, number]> = [];
    for (let t = 0; t <= MAX_UTTERANCE_MS; t += 500) l.push([t, -20]);
    expect(run(l)).toBe('done');
  });
  it('treats missing metering as silence', () => {
    expect(run([[0, -20], [300, -20], [400, NaN], [400 + END_SILENCE_MS, NaN]])).toBe('done');
  });
});

describe('isAlreadyPrepared', () => {
  it('matches the Android error', () => {
    expect(
      isAlreadyPrepared(
        new Error(
          "Call to function 'AudioRecorder.prepareToRecordAsync' has been rejected. Caused by: AudioRecorder has already been prepared. Stop or release the current session before preparing again.",
        ),
      ),
    ).toBe(true);
    expect(isAlreadyPrepared(new Error('permission denied'))).toBe(false);
  });
});

describe('rooms and voices that differ', () => {
  /** `level` at each moment, as the meter of a phone gives it. */
  function talk(room: number, voice: number, wobble = 12, was?: number) {
    const d = new SilenceDetector(was);
    const seen: string[] = [];
    let now = 0;
    const feed = (db: number, ms: number) => {
      for (const end = now + ms; now < end; now += 150) seen.push(d.feed(db, now));
    };
    feed(room, 1200);
    // Real speech goes up and down with each syllable.
    for (let i = 0; i < 12; i++) feed(i % 3 === 2 ? voice - wobble : voice, 150);
    const spoke = seen.includes('speaking');
    feed(room, 3000);
    return { spoke, end: d.state };
  }

  it('hears a quiet voice, or a phone with a weak microphone', () => {
    expect(talk(-65, -44)).toEqual({ spoke: true, end: 'done' });
  });
  it('knows the end of a sentence in a noisy room', () => {
    expect(talk(-38, -16)).toEqual({ spoke: true, end: 'done' });
  });
  it('still knows the noise with the next sentence, spoken at once', () => {
    const d = new SilenceDetector(-38);
    for (let t = 0; t < 1500; t += 150) d.feed(-38, t);
    expect(d.state).toBe('waiting');
  });
  it('is not started by a room that is only noisy', () => {
    const d = new SilenceDetector();
    for (let t = 0; t < 14_000; t += 150) d.feed(-36 + (t % 300 ? 2 : 0), t);
    // At first it may be taken for speech, but not for ever.
    expect(d.state).not.toBe('speaking');
  });
  it('tells a meter that never moves from silence', () => {
    const dead = new SilenceDetector();
    const quiet = new SilenceDetector();
    for (let t = 0; t <= DEAD_METER_MS; t += 100) {
      dead.feed(-160, t);
      quiet.feed(-90, t);
    }
    expect([dead.isDead(DEAD_METER_MS), quiet.isDead(DEAD_METER_MS)]).toEqual([true, false]);
  });
});
